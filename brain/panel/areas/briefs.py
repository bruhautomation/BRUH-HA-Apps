"""The morning brief, and the clock and calendar words other prompts borrow."""
from __future__ import annotations

import asyncio
import logging
import os
import time

import actions
import addon_options
import baselines
import brief
import checks
import closures
import engine
import findings_store
import notify_router
import numfmt
import rhythm
import schedule_store
import signals

import areas.activity as activity_area
import areas.card_runs as card_runs_area
import areas.diagnostics as diagnostics_area
import areas.healing as healing_area
import areas.look_context as look_context_area
import areas.notify as notify_area
import areas.signals_in as signals_in_area
import areas.voice as voice_area
from areas.options import _answer, eff_model
from areas.common import (
    _DOOR_PAIRS, _ENTITY_IN_TEXT_RE, _NAMES, _beat, _claude, _clock_style,
    _findings_notify_target, _local_now,
)

log = logging.getLogger("brain")


def _brief_enabled() -> tuple[bool, int]:
    opts = addon_options.snapshot() or {}
    on = opts.get("morning_brief")
    if on is None:
        on = os.environ.get("BRAIN_MORNING_BRIEF", "").lower() in (
            "true", "1", "yes")
    hour = notify_router.parse_hour(
        opts.get("morning_brief_hour")
        if opts.get("morning_brief_hour") is not None
        else os.environ.get("BRAIN_MORNING_BRIEF_HOUR", ""))
    return bool(on), 7 if hour is None else hour


async def _brief_overnight(now: float) -> dict:
    """The night's attributed changes and the house's states this morning.

    One logbook fetch and one states fetch, once a day. Neither is ever
    reported as a count — "31 changes with no recorded cause" is the
    logbook read aloud and nobody can act on it. The actions are read for
    one thing (whether a light still on was switched on by an automation,
    which means it is on on purpose) and the states are what
    `brief.morning_facts` reads for a door open at an odd hour or a light
    left on all night.
    """
    import aiohttp
    import ha_data  # noqa: PLC0415 — deferred, as every route that needs it

    out: dict = {}
    try:
        async with aiohttp.ClientSession() as session:
            try:
                mined = await actions.collect(
                    session, now - notify_area.BRIEF_NIGHT_HOURS * 3600, now,
                    await checks.snapshot._users(session))
                if mined.get("available"):
                    out["actions"] = mined.get("actions") or []
            except Exception as exc:  # noqa: BLE001 — a brief without the
                # night is still a brief; one that failed because of it is not.
                log.info("brief could not read the night: %s", exc)
            try:
                states = await ha_data._rest_get(session, "/states")
                if isinstance(states, list):
                    out["states"] = states
            except Exception as exc:  # noqa: BLE001 — same reason
                log.info("brief could not read the states: %s", exc)
    except Exception as exc:  # noqa: BLE001
        log.info("brief could not reach Home Assistant: %s", exc)
    return out


async def _brief_causes(now: float, state: dict, night: dict) -> list[dict]:
    """`brief.cause_names` for the things the brief is about. A thing that
    changed before the night's logbook read has its own change read too
    (two minutes round it, one per thing, `explain_change`'s fetch), so a
    cause on record for an older change is not refused for want of the
    record."""
    subjects = _brief_subjects(state)
    rows = list(night.get("actions") or [])
    start = now - notify_area.BRIEF_NIGHT_HOURS * 3600
    changed = {str(st.get("entity_id") or ""): actions.parse_when(
        st.get("last_changed")) for st in night.get("states") or ()
        if isinstance(st, dict)}
    for eid in subjects:
        when = changed.get(eid)
        if when is None or when >= start:
            continue
        try:
            mined = await activity_area._activity(when - 60, when + 60, eid)
        except Exception as exc:  # noqa: BLE001 — no record is no cause
            log.info("brief could not read what changed %s: %s", eid, exc)
            continue
        if mined.get("available"):
            rows += mined.get("actions") or []
    try:
        return brief.cause_names(night.get("states"), rows,
                                 dict(look_context_area._SWITCHED_ON_BY), subjects)
    except Exception as exc:  # noqa: BLE001 — no causes, never no brief
        log.info("brief could not read the causes: %s", exc)
        return []


# Every shown sentence says its clock times in this house's style
# (`numfmt.said_dates`, #1589): the leaf asks here.
numfmt.CLOCK_STYLE = _clock_style


def _brief_subjects(state: dict) -> list[str]:
    """Every entity the brief's reasons are about: a finding's own
    entity, a light left on, and any id a reason's text names."""
    out: list[str] = []

    def add(eid) -> None:
        eid = str(eid or "")
        if eid and "." in eid and eid not in out:
            out.append(eid)

    for f in list(state.get("new_findings") or [])[:brief.MAX_NEW] + list(
            state.get("still_open") or [])[:brief.MAX_STILL_OPEN]:
        add(f.get("entity_id"))
        for m in _ENTITY_IN_TEXT_RE.finditer(
                f"{f.get('text') or ''} {f.get('detail') or ''}"):
            if m.group(0) in _NAMES:
                add(m.group(0))
    for key in ("left_on", "paused_prints", "gone_quiet"):
        for row in ((state.get("morning") or {}).get(key) or [])[
                :brief.MAX_NAMED]:
            add(row.get("entity_id"))
    return out


def _about_lines(entities) -> list[str]:
    """One line per entity: what it is called, where, and its labels."""
    lines = []
    for eid in entities or ():
        row = _NAMES.get(str(eid)) or {}
        bits = [f"{row.get('name') or eid} ({eid})"]
        if row.get("area"):
            bits.append(f"in the {row['area']}")
        labels = [str(x).replace("_", " ") for x in row.get("labels") or []]
        if labels:
            bits.append("labels: " + ", ".join(labels))
        lines.append(", ".join(bits))
    return lines


def _on_a_card(entities, live: list[dict]) -> bool:
    """Whether an open card is about any of these entities."""
    wanted = set(entities)
    return any(f.get("entity_id") in wanted
               or wanted & set(f.get("items") or ()) for f in live)


def _brief_morning(now: float, night: dict, since: float,
                   live: list[dict]) -> dict:
    """`brief.morning_facts` over what `_brief_overnight` fetched; ``since``
    is when the last brief went and ``live`` the cards that are open."""
    if not night.get("states"):
        return {}
    try:
        tz, _name = baselines.house_timezone()
        bucket = baselines.hour_of_week(now, tz)
    except Exception:  # noqa: BLE001 — no clock is no closures answer
        tz, bucket = None, None
    try:
        store = closures.load()
    except Exception:  # noqa: BLE001 — an unreadable store answers nothing
        store = {}

    style = _clock_style()

    def clock(ts: float) -> str:
        local = _local_now(ts)
        return brief.format_clock(local.hour, local.minute, style)

    prints: list[dict] = []
    # What went quiet since the last brief and has a card open about it: a
    # device joining a card that was already there is news no new card says.
    quiet = [d for d in look_context_area._QUIET["devices"]
             if since < d["since"] <= now and _on_a_card(d["entities"], live)]
    try:
        if look_context_area._PRINTERS:
            prints = checks.chores.paused_prints({**look_context_area._PRINTERS, "states": {
                str(st.get("entity_id")): st for st in night["states"]
                if isinstance(st, dict)}}, now, since)
    except Exception as exc:  # noqa: BLE001 — a reason lost, not the brief
        log.info("brief could not read the printers: %s", exc)
    try:
        return brief.morning_facts(
            night.get("states") or [], night.get("actions") or [], now,
            prints=prints, quiet=quiet,
            closures_store=store, bucket=bucket, clock=clock,
            labels={eid: row.get("labels") for eid, row in _NAMES.items()
                    if isinstance(row, dict) and row.get("labels")},
            door_pairs=dict(_DOOR_PAIRS),
            drivers=dict(look_context_area._SWITCHED_ON_BY), looks=dict(look_context_area._HELD_LOOKS))
    except Exception as exc:  # noqa: BLE001 — a reason lost, not the brief
        log.info("brief could not read this morning: %s", exc)
        return {}


async def _send_brief(now: float, since: float) -> str:
    """Gather, decide, and only then ask. Returns what was sent, or ''.

    `since` is when the last brief went (0 for never): the caller stamps
    `BRIEF_STATE["last_sent"]` before this runs, so reading it here would
    make "new since the last brief" start at this very moment."""
    verdict, usage = {}, {}
    try:
        payload = await asyncio.to_thread(diagnostics_area._diagnostics_payload)
        verdict = payload.get("health") or {}
        usage = payload.get("usage") or {}
    except Exception as exc:  # noqa: BLE001 — the verdict is one reason of
        # several, and not having it is not a reason to skip the morning.
        log.info("brief could not read the health verdict: %s", exc)

    night = await _brief_overnight(now)
    live = await asyncio.to_thread(findings_store.list_all, "live")
    since = since or (now - 86400)
    state = brief.state_from(
        live, verdict, {}, since,
        await asyncio.to_thread(healing_area._healing_brief_lines),
        morning=_brief_morning(now, night, since, live), now=now,
        usage=usage)
    # What the quiet hours held for the morning is said here, in this one
    # message, rather than pushed beside it (#2045): read, not taken, so a
    # brief that fails leaves it for the flush. Only rows still open.
    by_ts = {int(f.get("ts") or 0): f for f in live}
    try:
        held = await asyncio.to_thread(
            notify_router.due_rows,
            set(by_ts) & await asyncio.to_thread(notify_area._held_sayable, now), now)
    except Exception as exc:  # noqa: BLE001 — the flush still has them
        log.info("brief could not read the held messages: %s", exc)
        held = []
    state["held"] = [by_ts[int(r.get("ts") or 0)] for r in held]

    reasons = brief.worth_saying(state)
    notify_area.BRIEF_STATE["last_reasons"] = reasons
    state["routine_names"] = brief.routine_names(night.get("states"))
    # What the reply may give as a cause, each for the one change it is on
    # record for (#2532): never a name some reason's text carries.
    state["cause_names"] = await _brief_causes(now, state, night)
    # The held rows in brAIn's own lines, under the paragraph: never left
    # to a model that has eighty words for everything else (#2045).
    held_rows = await asyncio.to_thread(
        findings_store.outbound, [r for r in held if isinstance(r, dict)])
    tail = brief.held_lines(held_rows)
    if not reasons and not tail:
        # The whole point. "All quiet" every morning is the message people
        # mute, and it would cost a Claude turn to produce.
        log.info("morning brief: nothing worth saying, not sent")
        return ""
    body = await _brief_paragraph(now, state, reasons) if reasons else ""
    if body is None:
        if not tail:
            return ""
        # The paragraph failed; what was held still goes, as one message.
        body = ""
    text = "\n".join(([body] if body else []) + tail)

    if body or not reasons:
        notify_area.BRIEF_STATE["last_error"] = ""
    notify_area.BRIEF_STATE["last_text"] = text
    schedule_store.set_text(notify_area.BRIEF_TEXT_KEY, text)
    # Its own title, not the findings composer's "brAIn found a problem"
    # with "[info]" in front of the paragraph.
    message = notify_router.compose_brief(text)
    sent = await notify_area._send_notification([{"text": text, "severity": "info"}],
                                    message=message, kind="brief")
    if sent and held:
        # Out of the queue only what the sent message carries, line for
        # line; a row its cap cut off stays for the flush.
        said = [int(r.get("ts") or 0) for r, line in zip(
            held_rows, (brief.held_line(r) for r in held_rows))
            if line and line in message[1]]
        await asyncio.to_thread(notify_router.drop, said)
    return text


async def _brief_paragraph(now: float, state: dict,
                           reasons: list[str]) -> str | None:
    """The model's paragraph for `reasons`, or None when there is none to
    send (`BRIEF_STATE["last_error"]` says why)."""
    local = _local_now(now)
    style = await asyncio.to_thread(_clock_style)
    state["clock_style"] = style
    wake = rhythm.wake_minute(rhythm.profile(), local)
    state["woke_at"] = ("" if wake is None else brief.format_clock(
        int(round(wake)) // 60 % 24, int(round(wake)) % 60, style))
    # The brief reads no memory and no measurements today, which is how
    # it can say the hall is cold in a house whose hall is always cold.
    # Both are handed in rather than fetched there: `brief.py` owns no
    # store, and a second answer to what this house is like is the drift
    # `_CARD_CONTRACT` is shared to avoid.
    state["house"] = await card_runs_area._house_prompt_block(now)
    # What brAIn knows about the things the reasons are ABOUT, and the
    # labels on them — not just the house's core facts. A brief handed
    # neither told somebody to switch off a switch labelled Always On.
    subjects = _brief_subjects(state)
    state["about"] = _about_lines(subjects)
    state["memory"] = await asyncio.to_thread(
        card_runs_area._memory_block, entities=subjects, query=look_context_area._subject_names(subjects))

    # Every time of day in the prompt is a token the model writes back and
    # the measured time fills (#1940): a reply that typed a time itself is
    # asked for once more with what it typed, and never sent as written.
    prompt, times = brief.tokenise(brief.frame(reasons, state))
    system = await asyncio.to_thread(voice_area._voiced, brief.SYSTEM)
    # And every reading is settled in `figures` before the message is
    # written (#2041): a reply that gave a reading and then corrected it
    # is asked for once more. The brief is never cut or edited, and the
    # retry never costs a reply the time check passed: an uncorrected
    # reply that passes is sent, else the last one that passes, whole.
    # And a reply that gives as a cause (its typed `causes`) an automation
    # or a script no reason names (#2405) blamed something with no run
    # behind it: asked for once more, and on a second such reply the
    # sentences giving that cause are left out; the morning is never lost
    # over it (with too little left, the reasons go in their own words).
    passed: list[tuple[str, list]] = []
    strays: list[str] = []
    found: list[dict] = []
    blamed: list[dict] = []
    names = list(state.get("routine_names") or [])
    allowed = list(state.get("cause_names") or [])
    why = ""
    for attempt in range(2):
        notes = ([brief.retry_note(strays)] if strays else []) + (
            [brief.contradiction_note(found)] if found else []) + (
            [brief.unrun_note(blamed)] if blamed else [])
        asked = prompt if not attempt else (
            prompt + "\n\n" + "\n\n".join(notes))
        result = await _claude(
            engine.run_analyst, asked, system,
            eff_model(), brief.TIMEOUT_S, brief.MAX_TURNS,
            "brief", job="brief", schema=brief.SCHEMA,
            allow=engine.BRIEF_TOOLS)
        if not result.get("ok"):
            why = str(result.get("error") or "no reply")
            log.warning("morning brief failed: %s", why)
            break
        message, figures = brief.reply_of(
            result.get("text") or result.get("raw") or "", _answer(result))
        blamed = brief.unrun_causes(brief.causes_of(_answer(result)),
                                    allowed, names)
        if blamed:
            log.warning("morning brief: the reply gave %s as a cause",
                        ", ".join(b["name"] for b in blamed[:4]))
            if not attempt:
                strays, found = [], []
                continue
            message = brief.without_causes(message, blamed)
            if len(brief.tidy(message)) < brief.MIN_CHARS:
                return brief.plain_reasons(reasons, blamed) or None
        body, strays = brief.fill(brief.tidy(message), times, style)
        if strays:
            why = ("the reply wrote a time of day itself instead of the "
                   "measured one, twice, so it was not sent")
            log.warning("morning brief: the reply typed a time (%s)",
                        ", ".join(strays[:4]))
            continue
        if not body:
            why = "the reply was too short to send"
            break
        found = brief.contradicted(message, figures)
        passed.append((message, found))
        if not found:
            break
    if not passed:
        notify_area.BRIEF_STATE["last_error"] = why or "no reply"
        log.warning("morning brief: %s", notify_area.BRIEF_STATE["last_error"])
        return None
    message = next((m for m, f in passed if not f), passed[-1][0])
    body, _strays = brief.fill(brief.tidy(message), times, style)
    if not body:
        notify_area.BRIEF_STATE["last_error"] = "the reply was too short to send"
        return None
    return body


async def _brief_loop():
    """Wake often, send at most once, and only when there is something to say."""
    await asyncio.sleep(notify_area.BRIEF_FIRST_DELAY_S)
    while True:
        _beat("brief")
        try:
            on, fallback = _brief_enabled()
            service, _sev = _findings_notify_target()
            now = time.time()
            local = _local_now(now)
            due = brief.due(now, local.hour * 60 + local.minute,
                            rhythm.wake_minute(rhythm.profile(), local),
                            fallback, notify_area.BRIEF_STATE["last_sent"])
            # The window is a signal whether or not a brief goes out. This
            # house waking up is a moment the look should read beside
            # whatever happened overnight, and gating it on an option
            # about phones would make the Resident's morning depend on
            # whether somebody wanted a push notification.
            if due and now - float(notify_area.BRIEF_STATE.get("signalled") or 0) > 3600:
                notify_area.BRIEF_STATE["signalled"] = now
                signals_in_area._resident_offer(signals.from_time(
                    "morning", now, text="this house is up for the day"))
            if on and service and due:
                # Stamped before the run, not after: a pass that takes
                # three minutes must not let the next tick start a
                # second one, and a failed brief is still this
                # morning's — retrying it all morning is worse.
                before = notify_area.BRIEF_STATE["last_sent"]
                notify_area.BRIEF_STATE["last_sent"] = now
                schedule_store.set(notify_area.BRIEF_SENT_KEY, now)
                notify_area.BRIEF_STATE["running"] = True
                try:
                    sent = await _send_brief(now, before)
                finally:
                    notify_area.BRIEF_STATE["running"] = False
                log.info("morning brief %s", "sent" if sent else "skipped")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("morning brief pass failed: %s", exc)
        await asyncio.sleep(notify_area.BRIEF_POLL_S)
