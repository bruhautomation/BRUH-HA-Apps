"""The Resident's investigations: the run, the case it files, and standing one down."""
from __future__ import annotations

import asyncio
import logging
import time

import also_found
import automation_gap
import automation_writer
import baselines
import began
import budget_lane
import camera_policy
import cited
import conversations
import corrections
import day_counts
import decision_trail
import device_fault
import engine
import findings_store
import gate
import numfmt
import outcomes
import past_answers
import resident
import rule_record
import run_queue
import same_look
import settings_store
import settled_normal
import signals
import textclip
import triage
import unusual_mute
import wrong_premise

import areas.card_runs as card_runs_area
import areas.changes as changes_area
import areas.dispatch as dispatch_area
import areas.look_context as look_context_area
import areas.outcomes as outcomes_area
import areas.resident_look as resident_look_area
import areas.settings_api as settings_api_area
import areas.signals_in as signals_in_area
import areas.understanding as understanding_area
import areas.voice as voice_area
from areas.options import _answer, eff_model
from areas.common import (
    _FACTS_CTX, _NAMES, _beat, _claude, _device_class, _local_now, _now_line,
    _record_usage,
)
from areas.jobs import (
    CLOSURE_SUBJECTS, ESCALATE_JOB, LEDGER, MAX_INVESTIGATIONS_PER_LOOK,
    RESIDENT_FIRST_DELAY_S, RESIDENT_LOOK_S, RESIDENT_PARKED,
    RESIDENT_PARKED_MAX, RESIDENT_PENDING, RESIDENT_QUEUE_MAX, RESIDENT_STATE,
    RESIDENT_TICK_S, SAFETY_SUBJECTS, _model_for, _note_step_down, _ran_tier,
    _resident_tier, _triage_runs_today,
)

log = logging.getLogger("brain")


async def _resident_investigations(queued: list[tuple[dict, str, int]],
                                   now: float, settings: dict,
                                   thinking: str) -> dict:
    """Spend at most `MAX_INVESTIGATIONS_PER_LOOK` runs, or none, each on
    the tier the dial or a typed model chose while that allowance lasts and
    on the planned one after it (`resident.investigation_tier`).

    What nothing may slow first (`_pressing`: a lock, a door, a leak, food,
    heat; and a step a person took, `ASKED_STEP_TAKEN`), then parked work —
    investigations an earlier look decided on and the ledger could not pay
    for — then this look's. The rest is let go a quarter of a day at a time
    (`Ledger.investigations_left`), a row a rule filed one quarter ahead of a
    live lead, and a parked reading that has gone back is dropped, on the
    trail, instead of looked into (`_parked_recovered`). What does not run is
    PARKED (`RESIDENT_PARKED`), never put back on the pending list: back
    there it was re-judged by a fresh paid look every minute while hot,
    with no memory of the verdict, and a hot one could spend the day's
    whole look allowance asking a question whose answer was already
    "investigate". An allowance that is spent is a reason to wait, never a
    reason to decide a signal was worth nothing; `investigations_waiting`
    says so on the diagnostics screen.
    """
    was_parked = {id(item) for item in RESIDENT_PARKED}
    work = list(RESIDENT_PARKED) + list(queued)
    RESIDENT_PARKED.clear()
    for signal, why, _refines in work:
        if "paced" not in signal:
            signal["paced"] = (why != look_context_area.ASKED_STEP_TAKEN
                               and not await asyncio.to_thread(
                                   signals_in_area._pressing, signal, now))
    work = sorted(_one_lead_each(work), key=lambda item: item[0]["paced"])
    cap = settings_api_area._investigations_a_day({"thinking": thinking})
    a_day = (0 if any(row["runs"] is None for row in cap)
             else sum(row["runs"] for row in cap))
    left: dict[int, int] = {}       # asked again only after one has run

    def paced_out(signal: dict, refines: int) -> bool:
        ahead = 1 if refines else 0
        if a_day and signal["paced"] and ahead not in left:
            left[ahead] = LEDGER.investigations_left(a_day, now, ahead)
        return bool(a_day and signal["paced"] and not left[ahead])

    ran, filed = 0, 0
    held: list[tuple[dict, str, int]] = []
    # The allowance is asked again only after an investigation has run:
    # until one has, nothing between two asks can spend it (a refusal
    # `continue`s without awaiting), and a long parked list asked the ledger
    # and the settings file once per item, every look.
    allowance: tuple[str, str] | None = None
    wanted = _resident_tier(resident.JOB_INVESTIGATE, thinking)
    for item in work:
        signal, why, refines = item
        if ran >= MAX_INVESTIGATIONS_PER_LOOK or paced_out(signal, refines):
            held.append(item)
            continue
        # A subject whose last report from brAIn was marked Wrong is not
        # looked into again (the store would fold the case away after the
        # run was paid for), and the trail says whose answer held it.
        # A fridge or freezer is the exception (`_food_past_wrong`): warm for
        # an hour is raised whatever was said of an earlier peak, and warm
        # for less waits here for the hour, or for it to cool.
        if not refines and float(signal.get("food_wait") or 0) > now:
            held.append(item)
            continue
        food = "" if refines else await signals_in_area._food_past_wrong(signal, now)
        if food == "since":
            signal["food_wait"] = now + signals_in_area.FOOD_RECHECK_S
            held.append(item)
            continue
        signal["food_warm"] = food == "hour"
        if not refines and food != "hour" and await asyncio.to_thread(
                _resident_answered_wrong, signal, now):
            await outcomes_area._outcome(signal, "duplicate", "", now, why, refines)
            continue
        if allowance is None:
            # The gate is asked before EVERY investigation, the first too:
            # a reserved look runs while the owner's budget is spent
            # (`_reserve_open`), and the reserve buys the look and nothing
            # after it, so its investigation is parked until the budget
            # allows like any other. And an investigation already run may
            # have been refused for the usage limit, so one refusal parks
            # the rest instead of starting them into the pause.
            held_by = resident_look_area._resident_gate(settings)
            allowance = (("", held_by) if held_by
                         else resident.investigation_tier(
                             LEDGER, wanted, thinking, now=now))
        tier, reason = allowance
        if not tier:
            RESIDENT_STATE["last_error"] = reason
            held.append(item)
            continue
        if id(item) in was_parked and await _parked_recovered(signal, now):
            continue
        ran += 1
        allowance = None
        left.clear()
        _note_step_down("investigations_stepped_down",
                        "the Resident's investigations", tier, reason)
        try:
            if await _resident_investigate(
                    signal, now, thinking, why=why, refines=refines,
                    tier="" if tier == wanted else tier):
                filed += 1
        except Exception as exc:  # noqa: BLE001 — one investigation that
            # fell over must not cost the rest of the batch its verdicts.
            log.warning("an investigation failed: %s", exc)
            RESIDENT_STATE["last_error"] = str(exc)[:200]
    if len(held) > RESIDENT_PARKED_MAX:
        resident_look_area._resident_drop("parked", len(held) - RESIDENT_PARKED_MAX)
        # The oldest ordinary ones go; the sort put those that press first.
        pressing = [i for i in held if not i[0]["paced"]]
        paced = [i for i in held if i[0]["paced"]]
        room = max(0, RESIDENT_PARKED_MAX - len(pressing))
        held = (pressing + paced[len(paced) - room:])[:RESIDENT_PARKED_MAX]
    RESIDENT_PARKED.extend(held)
    RESIDENT_STATE["investigations_waiting"] = len(RESIDENT_PARKED)
    RESIDENT_STATE["queue_len"] = len(RESIDENT_PENDING)
    return {"ran": ran, "filed": filed}


def _about_a_reading(signal: dict) -> bool:
    """A live signal about a number going from one value to another. One
    that stopped reporting, or changed to a word, is an event."""
    word = resident.move_of(signal)[0]      # "45%" is a word to it
    return (signal.get("kind") in ("state", "baseline")
            and not signal.get("finding_ts")
            and (not word or word[0] in "+-.0123456789")
            and signals_in_area._reading_now(str(signal.get("subject") or "")) is not None)


def _one_lead_each(work: list[tuple[dict, str, int]]
                   ) -> list[tuple[dict, str, int]]:
    """``work`` with one lead per live reading, the newest, in the place of
    the oldest. A row a rule filed is its own lead, and so are an event and
    a lead that presses (`_pressing`)."""
    newest: dict[tuple[str, str], tuple[dict, str, int]] = {}

    def key(at: int, item: tuple) -> tuple[str, str]:
        signal, _why, refines = item
        if refines or not signal["paced"] or not _about_a_reading(signal):
            return "", str(at)
        return "reading", str(signal.get("subject"))

    for at, item in enumerate(work):
        where = key(at, item)
        old = newest.get(where)
        if old is None or float(item[0].get("seen_at") or 0) >= float(
                old[0].get("seen_at") or 0):
            newest[where] = item
    return list(newest.values())


async def _parked_recovered(signal: dict, now: float) -> bool:
    """Whether a parked lead about a reading is over: read again now, it is
    one `_settled_moves` would not have sent to a look, which puts why on
    the trail. Never for what presses (`_pressing`), a row a rule filed, or
    an event, which has no reading to go back."""
    if not signal["paced"] or not _about_a_reading(signal):
        return False
    _kept, settled = await asyncio.to_thread(
        signals_in_area._settled_moves, [signal], now, await signals_in_area._controlled_holds([signal], now))
    for kind, count in settled.items():
        resident_look_area._resident_drop(kind, count)
    return bool(settled)


def _camera_grant(signal: dict, now: float) -> tuple[list[str], str]:
    """`(cameras, trip kind)` an investigation of this signal may look at.

    Nothing unless the signal is a safety trip or a closure, nothing unless
    somebody opted a camera in, and nothing once today's looks are spent —
    `camera_policy`'s rules, asked here so the run is never handed a tool
    it would only be refused at the chokepoint. The chokepoint asks again
    on every frame; this is what keeps the tool off a run that cannot use it.
    """
    try:
        opted = settings_store.load().get("camera_confirm") or []
    except Exception:  # noqa: BLE001 — unreadable settings allow no camera
        return [], ""
    if not opted:
        return [], ""
    trip = camera_policy.trip_kind(signal, safety_subjects=SAFETY_SUBJECTS,
                                   closure_subjects=CLOSURE_SUBJECTS)
    if not trip:
        return [], ""
    spent, error = camera_policy.used(_local_now(now).strftime("%Y-%m-%d"))
    if error or spent >= camera_policy.PER_DAY:
        return [], trip
    grant = camera_policy.grant_for(str(signal.get("subject") or ""), opted,
                                    _FACTS_CTX.get("entity_areas") or {})
    return grant, trip


async def _resident_investigate(signal: dict, now: float, thinking: str,
                                *, why: str = "", refines: int = 0,
                                tier: str = "") -> bool:
    """One signal looked into (`_look_into`), then the faults on other
    devices its runs named (`_file_also_found`), whatever became of the
    claim. Returns whether a case was filed or a row was rewritten."""
    replies: list[tuple[dict | None, set[str] | None]] = []
    try:
        return await _look_into(signal, now, thinking, replies, why=why,
                                refines=refines, tier=tier)
    finally:
        if replies:
            await asyncio.to_thread(_file_also_found, signal, replies,
                                    refines, now)


def _reading_muted(signal: dict, case: dict, now: float
                   ) -> tuple[str, str, str]:
    """``(entity, trail kind, sentence)`` when all ``case`` says is that a
    reading is unusual and the household muted that (`unusual_mute`), else
    three empty strings. What it is about is the readings it cites, whatever
    started the look, and every one of them has to be muted. Never for what
    presses, high stakes or the not-news floor, and never for another fault
    on the same thing."""
    none = ("", "", "")
    if resident.never_ignore(signal)[0] or signal.get("food_warm"):
        return none
    cited = [str(ev.get("entity") or "") for ev in case.get("evidence") or []
             if isinstance(ev, dict)]
    about = [e for e in dict.fromkeys(cited)
             if signals_in_area._reading_now(e) is not None]
    about = about or [str(case.get("entity_id") or "")
                      or findings_store.case_subject(
                          case, str(signal.get("subject") or ""))]
    if not unusual_mute.covers(case, set(cited) - {""}, set(about)):
        return none
    said = none
    for eid in about:
        if (not eid
                or signals_in_area._pressing(
                    {"kind": "baseline", "subject": eid}, now)
                or findings_store.not_news_floor(
                    {**case, "entity_id": eid,
                     "source": findings_store.RESIDENT_SOURCE})):
            return none
        kind, why = unusual_mute.why(eid, now)
        if not kind:
            return none
        said = said if said[0] else (eid, kind, why)
    return said


def _file_also_found(signal: dict, replies: list, refines: int,
                     now: float) -> None:
    """File the other devices' faults an investigation's replies named
    (`also_found`), each to wait for a look of its own, and put every one
    that is not filed on the trail with the reason. What the store took is
    what it returned, never what it was handed. Never raises: the claim
    these came with has already been dealt with."""
    try:
        rows = also_found.named(answer for answer, _read in replies)
        if not rows:
            return
        subject = str(signal.get("subject") or "")
        refining = (findings_store.get(refines) if refines else None) or {}
        own = {str(refining.get("entity_id") or "")} | {
            findings_store.case_subject(answer, subject)
            for answer, _read in replies if isinstance(answer, dict)}
        read = (None if any(seen is None for _reply, seen in replies)
                else set(look_context_area._signal_entities(signal)).union(
                    *(seen for _reply, seen in replies)))
        file, refused = also_found.sort_out(
            rows, own=own, read=read, names=_NAMES,
            settled=look_context_area._settled_devices()[0],
            about=past_answers.report_of)
        for row in list(file):
            _eid, kind, muted = _reading_muted(signal, row, now)
            if kind:
                file.remove(row)
                refused.append((row, kind, muted))
        why_not: dict[str, str] = {}
        filed = findings_store.add_many(triage.gate([
            {**row, "severity": "warning", "apart": sorted(own),
             "source": findings_store.RESIDENT_SOURCE,
             "source_title": findings_store.RESIDENT_TITLE}
            for row in file]), why_not=why_not)
        took = {row["entity_id"] for row in filed}
        refused += [(row, "held", why_not[row["text"]])
                    if row["text"] in why_not else
                    (row, "dedupe", "brAIn already has this report, or it "
                     "was answered or turned off.")
                    for row in file if row["entity_id"] not in took]
        decision_trail.note_many([
            {"kind": kind, "subject": row["entity_id"], "check": "resident",
             "reason": reason, "text": row["text"]}
            for row, kind, reason in refused], now)
        log.info("an investigation of %s named %d other fault(s): %d filed, "
                 "%d turned away", subject, len(rows), len(filed),
                 len(refused))
    except Exception as exc:  # noqa: BLE001 — see above
        log.warning("could not file what an investigation of %s also found: "
                    "%s", signal.get("subject"), exc)


async def _refuse_length(signal: dict, reason: str, run_id: str, now: float,
                         why: str, refines: int, claim: str = "") -> bool:
    """An answer whose length of time is not the measured one is not used: the
    row keeps its rule's own words and is shown (`_resident_apply`)."""
    RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
    signal["draft_refused"] = True
    said = f"brAIn's closer look was not used: {reason}"
    log.info("an investigation of %s gave a length history does not bear "
             "out; refused", signal.get("subject"))
    await asyncio.to_thread(decision_trail.note_many, [{
        "kind": "look_refused", "subject": str(signal.get("subject") or ""),
        "check": str(signal.get("source") or "").removeprefix("check:"),
        "reason": said, "text": claim or str(signal.get("text") or "")}], now)
    await outcomes_area._outcome(signal, "refused", run_id, now, why, refines,
                                 said=said)
    return False


async def _look_into(signal: dict, now: float, thinking: str, replies: list,
                     *, why: str = "", refines: int = 0,
                     tier: str = "") -> bool:
    """One signal, read properly. Returns whether a case was filed or a row
    was rewritten. ``replies`` is given every answer a run made, with what
    that run read, before anything here can turn the answer away.

    `run_analyst` and not `run_agent`: this runs unattended, so it gets
    tools that only READ — asserted from both ends in `engine`, because
    `--allowedTools` governs what runs without a prompt and a headless run
    cannot be prompted. Nothing an investigation says may change a house;
    what it produces is a claim with the endings on it.

    ``refines`` is the row this signal came from — a check's finding, or
    the safety lane's card — and the run REWRITES it (`findings_store.
    refine`) or, saying so, holds it back (`hold_after_look`). It is kept
    out of the open-cases list it is shown, because a run told that the
    one thing it was sent to look at is a thing it may not claim could
    only abstain or file a sibling card. ``tier`` is a tier to run on in
    place of the one chosen, as `_resident_look`'s is.
    """
    RESIDENT_STATE["last_investigation_at"] = now
    refining = (await asyncio.to_thread(findings_store.get, refines)
                if refines else None)
    exclude = {str((refining or {}).get(k) or "") for k in ("claim", "text")}
    rows = signals.prompt_rows([signal], now, numbered=False)
    about = look_context_area._signal_entities(signal) + outcomes.scope_subjects([signal])
    # The grant is decided before the prompt is built, because the line
    # that offers the camera belongs above the sign-off, not after it.
    grant, trip = await asyncio.to_thread(_camera_grant, signal, now)
    on_device, device_read = look_context_area._device_rows(about)
    # The owner's earlier Wrong answers about these things, by id (#2534):
    # the run judges whether one settles what it found, and says which.
    answer_rows, offered = await asyncio.to_thread(_owner_answers, about)
    prompt = resident.investigate_prompt(
        signal,
        await asyncio.to_thread(card_runs_area._memory_block, entities=about,
                                query=look_context_area._subject_names(about)),
        await card_runs_area._house_prompt_block(now),
        await asyncio.to_thread(resident_look_area._open_case_rows, exclude=exclude),
        used_by=look_context_area._used_by_rows(about),
        controlled_by=look_context_area._controlled_by_rows(about),
        on_device=on_device,
        identity=look_context_area._identity_rows(about),
        weather_line=look_context_area._weather_line(about, now),
        signal_row=rows[0] if rows else "", why=why, refining=refining,
        now_line=_now_line(now),
        examples=await asyncio.to_thread(outcomes_area._outcome_examples, [signal], now,
                                         investigating=True),
        situation_line=await asyncio.to_thread(understanding_area._situation_line, now),
        camera_line=camera_policy.prompt_line(grant, trip),
        owner_answers=answer_rows)
    model, extra = _model_for(resident.JOB_INVESTIGATE, tier)
    result = await _claude(
        engine.run_analyst, prompt,
        # The report's words are read on Today and on a phone: the voice,
        # except on the safety lane, where the report is plain.
        await asyncio.to_thread(voice_area._voiced, resident.investigate_system(refining),
                                plain=bool(signal.get("hot"))),
        model,
        resident.INVESTIGATE_TIMEOUT_S, resident.INVESTIGATE_MAX_TURNS,
        "resident", job=resident.JOB_INVESTIGATE, schema=resident.CASE_SCHEMA,
        camera_grant=tuple(grant), **extra,
        priority=(run_queue.SAFETY if signal.get("hot")
                  else run_queue.SCHEDULED))
    run_id = str((result.get("meta") or {}).get("session_id") or "")
    cost = await asyncio.to_thread(_record_usage, result, "resident-investigate")
    LEDGER.record(resident.JOB_INVESTIGATE, int(cost.get("total") or 0), now,
                  tier=_ran_tier(result, resident.JOB_INVESTIGATE))
    if not result.get("ok"):
        log.info("an investigation of %s came back empty: %s",
                 signal.get("subject"), result.get("error") or "no answer")
        await outcomes_area._outcome(signal, "failed", run_id, now, why, refines)
        return False

    answer = _answer(result)
    read = await asyncio.to_thread(_entities_read, result)
    replies.append((answer, read))
    if refining is not None:
        dismissal = resident.parse_dismissal(answer)
        refused = began.refusal(dismissal, signal.get("began"), now)
        if refused:
            return await _refuse_length(signal, refused, run_id, now, why,
                                        refines)
        if dismissal:
            held = await asyncio.to_thread(findings_store.hold_after_look,
                                           refines, dismissal, run_id, now)
            if held:
                normal = settled_normal.said_normal(answer)
                if normal is not None:
                    await asyncio.to_thread(settled_normal.remember, refines,
                                            normal, now)
                await asyncio.to_thread(
                    decision_trail.note_many, decision_trail.rows_for(
                        [refining], "held", dismissal), now)
            log.info("an investigation found nothing in %s%s",
                     refining.get("text"),
                     "" if held else " (the row had moved on; left as it is)")
            await outcomes_area._outcome(signal, "held" if held else "moved_on", run_id,
                           now, why, refines, row=held, said=dismissal)
            return False

    # What the run actually read. `parse_case` refuses a case whose
    # evidence names anything else — WHOLE, rather than trimming the row,
    # because the claim was reasoned from it and dropping the row leaves
    # the conclusion wearing the evidence that survived. None when the
    # transcript could not be read, which checks nothing: "I could not
    # look" must not throw a real investigation away.
    if read is not None:
        # The signal's own entities, and the readings of the device they
        # are on that the prompt handed over (`_device_rows`).
        read |= set(look_context_area._signal_entities(signal)) | device_read
    case = resident.parse_case(answer, read_entities=read)
    if case is None:
        if read is not None and resident.parse_case(answer) is not None:
            RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
            log.warning("an investigation of %s cited evidence it never read; "
                        "its case was refused", signal.get("subject"))
            await outcomes_area._outcome(signal, "refused", run_id, now, why, refines)
        else:
            log.info("the investigation of %s made no claim",
                     signal.get("subject"))
            await outcomes_area._outcome(signal, "no_claim", run_id, now, why, refines)
        return False

    if case.get("escalate"):
        case = await _resident_escalate(case, signal, now, thinking, read,
                                        replies, why=why, refining=refining,
                                        owner_answers=answer_rows)
        if case is None:
            log.info("a stronger look withdrew the case about %s",
                     signal.get("subject"))
            await outcomes_area._outcome(signal, "withdrawn", run_id, now, why, refines,
                           escalated=True)
            return False
    # "It did not run" compared with a reading its own automations never
    # read is a claim about a rule the house does not have: refused, with
    # the automations' own triggers as the reason on the trail.
    ungrounded = resident.ungrounded_did_not_run(case, look_context_area._DRIVEN_BY)
    if ungrounded:
        RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
        log.info("an investigation of %s said a device did not run against a "
                 "reading its automations never read; refused: %s",
                 signal.get("subject"), ungrounded)
        await asyncio.to_thread(decision_trail.note_many, [{
            "kind": "explained",
            "subject": str(signal.get("subject") or ""),
            "check": "resident", "reason": ungrounded,
            "text": str(case.get("claim") or "")}], now)
        await outcomes_area._outcome(signal, "refused", run_id, now, why, refines,
                       said=ungrounded)
        return False
    # A temperature a person would read in a unit the house does not use
    # is a comparison made in that unit (#2046): a °F probe's -4 set beside
    # a -15 °C target. Refused, with the figure on the trail; a safety
    # signal is never dropped over its wording (`_never_dropped`).
    # Each temperature that is a sensor's recorded reading is said in the
    # house's unit by code, from the sensor's own unit, and one that is the
    # sensor's number under the house's unit disagrees with it (#2410).
    case, foreign = resident.settle_readings(
        case, resident.case_readings(case, look_context_area._recorded_reading, look_context_area._declared_unit),
        numfmt.house_unit())
    foreign = foreign or resident.foreign_temperature(case,
                                                      numfmt.house_unit())
    if foreign and await look_context_area._never_dropped(signal, case):
        log.info("an investigation of %s wrote a temperature in a unit the "
                 "house does not use; filed, as a safety signal: %s",
                 signal.get("subject"), foreign)
        foreign = ""
    if foreign:
        RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
        log.info("an investigation of %s wrote a temperature in a unit the "
                 "house does not use; refused: %s",
                 signal.get("subject"), foreign)
        await asyncio.to_thread(decision_trail.note_many, [{
            "kind": "explained",
            "subject": str(signal.get("subject") or ""),
            "check": "resident", "reason": foreign,
            "text": str(case.get("claim") or "")}], now)
        await outcomes_area._outcome(signal, "refused", run_id, now, why, refines,
                       said=foreign)
        return False
    # A conclusion drawn from a sensor the owner called broken is a
    # conclusion about nothing (`corrections.known_faulty`), and a device the
    # owner has settled — finished with, broken, Stop watching — is not
    # named again beside something else (#1132): the case about it is
    # refused, and its mentions in another case are left out
    # (`resident.leave_out_settled`). A signal the never-ignore floors hold
    # (safety, protected, hot) is still looked at.
    if not resident.never_ignore(signal)[0]:
        settled, names = await asyncio.to_thread(look_context_area._settled_devices)
        case, broken = resident.leave_out_settled(
            case, str(signal.get("subject") or ""), settled, names)
        if broken:
            RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
            log.info("an investigation of %s rests on a device the owner "
                     "settled; refused", signal.get("subject"))
            await asyncio.to_thread(decision_trail.note_many, [{
                "kind": "explained",
                "subject": str(signal.get("subject") or ""),
                "check": "resident", "reason": broken,
                "text": str(case.get("claim") or "")}], now)
            await outcomes_area._outcome(signal, "refused", run_id, now, why, refines,
                           said=broken)
            return False
        left = case.pop("left_out", None)
        if left:
            await asyncio.to_thread(decision_trail.note_many, [{
                "kind": "exception", "subject": eid, "check": "resident",
                "reason": settled.get(eid, ""),
                "text": "left out of a report about "
                        + str(signal.get("subject") or "something else")}
                for eid in left], now)
    # The owner already said what this thing is like (#2534): the run was
    # handed their earlier Wrong answers about these things and named, by
    # id, the one that settles what it found (`relied_on`). Whether a new
    # complaint is that trait is the run's judgement; code only checks the
    # id names an answer it was handed about the case's OWN entity, and
    # keeps every floor. The trail and the verdict log quote the answer.
    trait = await _owner_settled_trait(signal, case, refining, offered)
    if trait:
        RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
        log.info("an investigation of %s repeats what the owner already "
                 "answered; not raised", signal.get("subject"))
        await asyncio.to_thread(decision_trail.note_many, [{
            "kind": "explained",
            "subject": str(signal.get("subject") or ""),
            "check": "resident", "reason": trait,
            "text": str(case.get("claim") or "")}], now)
        if refining is not None:
            held = await asyncio.to_thread(findings_store.hold_after_look,
                                           refines, trait, run_id, now)
            await outcomes_area._outcome(signal, "held" if held else "moved_on", run_id,
                           now, why, refines, row=held, said=trait)
        else:
            await outcomes_area._outcome(signal, "refused", run_id, now, why, refines,
                           said=trait)
        return False
    # "It is idle" about a machine whose every starting automation waits on
    # a reading that is not past its threshold now is the rule working
    # (#558); "where is it?" or "how is it disarmed?" put to the owner while
    # the registry or an automation already says is brAIn's own homework
    # (#561). Nothing is filed, and the trail says what answered it.
    waits = (resident.not_due(case, look_context_area._DRIVEN_BY, look_context_area._live_reading, look_context_area._DRIVEN_ALIASES,
                              look_context_area._unit_of)
             or look_context_area._registry_answers(case, str(signal.get("subject") or "")))
    # A reading said to be wrong is read against what that entity usually
    # reads (`resident.against_usual`): inside its own band a new problem is
    # not filed; either way the case carries the band. A signal the
    # never-ignore floors hold is never refused by it, only given the band.
    if not waits and refining is None:
        normal, case = await look_context_area._usual_gate(
            case, str(signal.get("subject") or ""), now)
        if normal and not resident.never_ignore(signal)[0]:
            waits = normal
    # "Open for 70 minutes" is read against the door's own last open and
    # close (#580).
    refused = began.refusal(began.of_case(case), signal.get("began"), now)
    if refused and not waits:
        return await _refuse_length(signal, refused, run_id, now, why, refines,
                                    str(case.get("claim") or ""))
    if not waits:
        waits, case = await look_context_area._resident_history_gates(
            case, now, floor=bool(resident.never_ignore(signal)[0]))
    if waits:
        RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
        log.info("an investigation of %s claimed what the house already "
                 "answers; refused: %s",
                 signal.get("subject"), waits)
        await asyncio.to_thread(decision_trail.note_many, [{
            "kind": "explained",
            "subject": str(signal.get("subject") or ""),
            "check": "resident", "reason": waits,
            "text": str(case.get("claim") or "")}], now)
        await outcomes_area._outcome(signal, "refused", run_id, now, why, refines,
                       said=waits)
        return False
    # The row's premise is wrong and the reply has no correction to make: the
    # rule's advice cannot stay up beside that (#3214).
    if (refining is not None and wrong_premise.found(case)
            and not str(case.get("fix") or "").strip()
            and not resident.never_ignore(signal)[0]
            and not same_look.floor(
                {**refining, **({"stakes": "high"}
                                if case.get("stakes") == "high" else {})})):
        said = textclip.shorten(str(case.get("detail") or case.get("claim")
                                    or "").strip(), triage.MAX_REASON)
        held = await asyncio.to_thread(findings_store.hold_after_look,
                                       refines, said, run_id, now)
        if held:
            await asyncio.to_thread(wrong_premise.strip_held, [refines])
            await asyncio.to_thread(
                decision_trail.note_many,
                decision_trail.rows_for([refining], "held", said), now)
        await outcomes_area._outcome(signal, "held" if held else "moved_on",
                                     run_id, now, why, refines, row=held,
                                     said=said)
        return False
    # A reply whose own step says nothing is needed is a headline withdrawn
    # by its text (#604), and one with no step at all leaves the reader not
    # knowing whether to act (#616): neither is filed. A row brAIn filed is
    # held with the reply's sentence, so the person can still put it back.
    # A reply that says the house already holds the answer (#697) says so
    # in a word, and the word is not read over a never-ignore floor: a
    # tripped detector or a protected lock is looked at whatever a run
    # says about what the house knows (the same floor the gate above and
    # the first look hold).
    # The not-news floor too (#790): a lock, a security check, a critical
    # row or a leak or smoke sensor is reported whatever the word said.
    code, said = resident.unfinished(
        case, resident.never_ignore(signal)[0] or signal.get("food_warm")
        or findings_store.not_news_floor({
            **(refining or {}),
            **({"stakes": case["stakes"]} if case.get("stakes") else {}),
            "entity_id": (str((refining or {}).get("entity_id") or "")
                          or str(case.get("entity_id") or "")
                          or str(signal.get("subject") or "")),
            "source": str((refining or {}).get("source")
                          or signal.get("source") or "")}))
    if code:
        log.info("an investigation of %s was not a finding (%s)",
                 signal.get("subject"), code)
        if code in ("nothing_needed", "already_known") and refining is not None:
            held = await asyncio.to_thread(findings_store.hold_after_look,
                                           refines, said, run_id, now)
            await outcomes_area._outcome(signal, "held" if held else "moved_on", run_id,
                           now, why, refines, row=held, said=said)
            return False
        if code == "already_known":
            # Nothing to hold for a fresh signal: the trail says what
            # answered it, the way the registry's and the history's
            # answers are written, so the reason is not lost in a run.
            await asyncio.to_thread(decision_trail.note_many, [{
                "kind": "explained",
                "subject": str(signal.get("subject") or ""),
                "check": "resident", "reason": said,
                "text": str(case.get("claim") or "")}], now)
        await outcomes_area._outcome(signal, "no_claim", run_id, now, why, refines,
                       said=said)
        return False
    # A cause in one of the house's own automations: the step is what to do
    # now, and the change is offered, or why it is not.
    case = automation_gap.settle(case, {
        e: str((r or {}).get("name") or "") for e, r in dict(_NAMES).items()},
        lambda e: automation_writer.is_protected(
            e, automation_writer.protected_patterns()))
    # The word, read: a case that is filed past it does not carry it.
    case.pop("already", None)
    case.pop("relied_on", None)
    # The household asked not to hear that this reads unusually: the same
    # deviation is not brAIn's question either (#3141).
    if refining is None:
        eid, kind, muted = await asyncio.to_thread(_reading_muted, signal,
                                                   case, now)
        if kind:
            RESIDENT_STATE["refused"] = RESIDENT_STATE.get("refused", 0) + 1
            await asyncio.to_thread(decision_trail.note_many, [{
                "kind": kind, "subject": eid, "check": unusual_mute.CHECK,
                "reason": muted, "text": str(case.get("claim") or "")}], now)
            await outcomes_area._outcome(signal, "refused", run_id, now, why,
                                         refines, said=muted)
            return False
    # The signal that started it, folded in — because "what made brAIn look"
    # is evidence about the claim and the run has no way to cite it: it was
    # handed the line rather than reading it off the house.
    case["evidence"] = (case.get("evidence") or []) + resident_look_area._case_evidence(signal)
    case_run = str(case.pop("_run_id", "") or run_id)
    case["run_id"] = case.get("run_id") or case_run
    case["investigation"] = {"run_id": case_run}
    # The entity the case is about: the signal it was sent to look at, else
    # the one device its evidence names (`findings_store.case_subject`).
    subject = findings_store.case_subject(case, str(signal.get("subject") or ""))
    if subject and refining is None:
        case = device_fault.keyed(
            {**case, "entity_id": subject}, subject, look_context_area._DEVICE_OF,
            look_context_area._DEVICES, findings_store.LIVE_STATES, now)
        subject = case["entity_id"]
    if subject:
        case["entity_id"] = subject
        case.update(await asyncio.to_thread(signals_in_area._reading_filed, subject))
        if signal.get("food_warm") and subject == signal.get("subject"):
            case["food_warm"] = True
    # What the household already told brAIn about the things it is about
    # (#1665): said on the case, so a proposal is never read as if they had
    # not answered — the look was handed the same words.
    case = await asyncio.to_thread(cited.case, case,
                                   _case_subjects(signal, case), dict(_NAMES))
    # The endings the case named, read against the house now (#2048,
    # #2042).
    case = look_context_area._case_as_read(case, signal, refining)

    if refining is not None:
        # A row from a rule nobody here has ever agreed with is shown only on
        # a measurement its investigation read (1577); otherwise it is held
        # with that record, in History, and the trail says so.
        gate = await asyncio.to_thread(
            _record_gate, signal, {run_id, case_run})
        if gate:
            held = await asyncio.to_thread(findings_store.hold_after_look,
                                           refines, gate, case_run, now,
                                           by_record=True)
            if held:
                await asyncio.to_thread(decision_trail.note_many, [{
                    "kind": "record",
                    "subject": str(refining.get("entity_id") or ""),
                    "check": str(refining.get("source") or "")
                    .removeprefix("check:"),
                    "reason": gate,
                    "text": str(refining.get("text") or "")}], now)
            await outcomes_area._outcome(signal, "held" if held else "moved_on", case_run,
                           now, why, refines, row=held, case=case, said=gate)
            return False
        row = await asyncio.to_thread(findings_store.refine, refines, case,
                                      case_run, now)
        if row is None:
            log.info("the row an investigation refined had moved on")
            await outcomes_area._outcome(signal, "moved_on", case_run, now, why, refines)
            return False
        log.info("the Resident rewrote a row after looking: %s",
                 row.get("claim") or row.get("text"))
        await outcomes_area._outcome(signal, "refined", case_run, now, why, refines,
                       row=row, case=case, escalated=case_run != run_id)
        return True

    # While the household's record stands brAIn's own reports down, a case
    # no measurement backs is filed held, with the record as its reason.
    stood_down = await asyncio.to_thread(
        _resident_stand_down, signal, case, {run_id, case_run}, now)
    filed = await asyncio.to_thread(
        findings_store.add_case, case, run_id=case_run, when=now,
        held=stood_down, past_wrong=case.get("food_warm") is True)
    if filed is not None and stood_down:
        RESIDENT_STATE["stood_down"] += 1
        log.info("the Resident set a case aside on its record: %s",
                 filed["text"])
        await asyncio.to_thread(decision_trail.note_many, [{
            "kind": "held", "subject": str(filed.get("entity_id") or ""),
            "check": findings_store.RESIDENT_SOURCE, "reason": stood_down,
            "text": str(filed.get("claim") or filed.get("text") or "")}], now)
        await outcomes_area._outcome(signal, "held", case_run, now, why, refines,
                       row=filed, case=case, said=stood_down)
        return False
    if filed is None:
        # The store already holds this claim, in any status or in the
        # settled ledger. Counted rather than filed twice, which is what
        # makes a re-report silent and a dismissal permanent.
        RESIDENT_STATE["duplicates"] += 1
        log.info("an investigation reached a claim the house already holds")
        await outcomes_area._outcome(signal, "duplicate", case_run, now, why, refines,
                       case=case)
        return False
    if signals_in_area._ordinary(signal, now):
        LEDGER.note_card(findings_store.normalize(filed["text"]), now)
    await dispatch_area._announce_findings([filed])
    log.info("the Resident filed a %s case: %s", filed.get("kind", "problem"),
             filed["text"])
    await outcomes_area._outcome(signal, "filed", case_run, now, why, refines, row=filed,
                   case=case, escalated=case_run != run_id)
    return True


def _owner_answers(entities) -> tuple[list[str], dict[str, str]]:
    """``(prompt rows, {answer id: entity})``: the owner's earlier Wrong
    answers about these entities, in their words, with what the report said
    and when (`past_answers.wrong_answers_about`, any producer, #2534).
    The ids are stable (`past_answers.owner_answer_id`), so a look names
    one in `relied_on` and code checks it against this map. Never raises."""
    try:
        found = past_answers.wrong_answers_about(
            [str(e) for e in entities or () if e])
    except Exception as exc:  # noqa: BLE001 — unread lists nothing
        log.debug("could not read the owner's answers: %s", exc)
        return [], {}
    rows: list[str] = []
    offered: dict[str, str] = {}
    for eid, entries in found.items():
        name = str((_NAMES.get(eid) or {}).get("name") or "")
        label = f"{eid} ({name})" if name and name != eid else eid
        for entry in entries:
            aid = str(entry.get("answer_id") or "")
            if not aid or aid in offered:
                continue
            offered[aid] = eid
            at = findings_store._wrong_at(entry)  # noqa: SLF001
            when = _local_now(at).strftime("%-d %b %Y") if at else ""
            report = textclip.shorten(" ".join(str(
                findings_store.settled_title(entry)
                or entry.get("text") or "").split()), 160)
            note = textclip.shorten(" ".join(str(
                entry.get("note") or "").split()), 200)
            rows.append(f"[{aid}] {label}: "
                        + (f"on {when}, " if when else "")
                        + f"a report said “{report}”; it was marked wrong: “{note}”")
    return rows, offered


# A report this old means the entity has stopped answering (#2534): no
# answer about what a thing is like covers it dropping out.
OWNER_ANSWER_STALE_S = 24 * 3600


async def _owner_settled_trait(signal: dict, case: dict,
                               refining: dict | None,
                               offered: dict[str, str]) -> str:
    """The sentence a case is set aside with because the run said, by id,
    that one of the owner's earlier Wrong answers settles it (#2534), or "".

    Only when the case's `relied_on` names an answer the run was handed
    (``offered``: id → entity, `_owner_answers`) and that answer is about
    the case's OWN entity: the one its title, fix or evidence is about
    (`findings_store.case_subject` without the signal's subject), else the
    row it refines — never the sensor that started the look unless it is
    that entity. Never for high stakes, the not-news floor, food or water
    (`corrections.food_floor`, a cold store or water by structure), a
    protected entity, `_never_dropped`, or a dropout: the case says a
    reading is out of date (`stale`), or the entity reads unavailable or
    unknown now, or has not reported for `OWNER_ANSWER_STALE_S`. Never
    raises; anything unread raises the case."""
    try:
        aid = resident.answer_id(case.get("relied_on"))
        if not aid or aid not in (offered or {}):
            return ""
        if str(case.get("stakes") or "") == "high" or case.get("stale"):
            return ""
        own = (findings_store.case_subject(case, "")
               or str((refining or {}).get("entity_id") or ""))
        if not own or offered[aid] != own:
            return ""
        row = {**(refining or {}), **case, "entity_id": own,
               "source": str((refining or {}).get("source")
                             or findings_store.RESIDENT_SOURCE)}
        if (findings_store.not_news_floor(row)
                or rule_record.never_held(row)):
            return ""
        klass = _device_class(own)
        name = str((_NAMES.get(own) or {}).get("name") or "")
        if corrections.food_floor(own, device_class=klass, name=name):
            return ""
        baseline = await asyncio.to_thread(
            lambda: (baselines.load().get("entities") or {}).get(own))
        if budget_lane.kind_of(own, klass, baseline) in (
                budget_lane.COLD, budget_lane.WATER):
            return ""
        if await _owner_answer_dropout(own) or await look_context_area._never_dropped(
                signal, case):
            return ""
        entry = next((e for e in (await asyncio.to_thread(
            past_answers.wrong_answers_about, [own])).get(own) or ()
            if e.get("answer_id") == aid), None)
        if entry is None:
            return ""
        said = textclip.shorten(" ".join(str(
            entry.get("note") or "").split()), 160)
        return (f"You marked an earlier report about {name or 'it'} wrong "
                f"(“{said}”), so brAIn did not raise this about it again.")
    except Exception as exc:  # noqa: BLE001 — an unread answer holds nothing
        log.debug("could not read the owner's answers for a case: %s", exc)
        return ""


async def _owner_answer_dropout(entity: str) -> bool:
    """Whether ``entity`` has stopped answering, read off its state now:
    unavailable or unknown, or no report for `OWNER_ANSWER_STALE_S`. A
    state that cannot be read counts as stopped (the case is raised)."""
    import datetime  # noqa: PLC0415 — the module has no other need of it

    import ha_data  # noqa: PLC0415 — deferred, as every route that needs it
    try:
        st = (await ha_data.entity_states([entity])).get(entity)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read %s for a dropout: %s", entity, exc)
        return True
    if not isinstance(st, dict):
        return True
    if str(st.get("state") or "").strip().lower() in (
            "", "unavailable", "unknown"):
        return True
    stamp = st.get("last_reported") or st.get("last_updated")
    if not stamp:
        return False
    try:
        at = datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return False
    return time.time() - at.timestamp() > OWNER_ANSWER_STALE_S


def _wrong_covering(signal: dict) -> dict | None:
    """The Wrong that answers what this signal could be about: the same
    kind of fault on its subject (`_signal_faults`), a reading no further
    out than it was then (`past_answers.answered_wrong_about`)."""
    subject = str((signal or {}).get("subject") or "")
    return past_answers.answered_wrong_about(
        subject, findings_store.RESIDENT_SOURCE,
        faults=signals_in_area._signal_faults(signal), level=signals_in_area._reading_now(subject))


def _resident_answered_wrong(signal: dict, now: float) -> bool:
    """Whether the household already marked brAIn's own report of this
    Wrong (`_wrong_covering`), writing the decision when it did. Never a
    signal the never-ignore floors keep."""
    if resident.never_ignore(signal)[0]:
        return False
    subject = str(signal.get("subject") or "")
    entry = _wrong_covering(signal)
    if entry is None:
        return False
    RESIDENT_STATE["duplicates"] += 1
    said = textclip.shorten(str(entry.get("text") or ""), 120)
    decision_trail.note_many([{
        "kind": "dedupe", "subject": subject,
        "check": findings_store.RESIDENT_SOURCE,
        "reason": ("You marked brAIn's report about it wrong"
                   + (f" (“{said}”)" if said else "")
                   + ", so brAIn did not look into it again."),
        "text": str(signal.get("text") or "")}], now)
    return True


def _unconfirmed_record(signal: dict) -> dict | None:
    """The scorecard row of the rule a filed row's signal came from, when
    that rule is held and nobody here has ever agreed with it
    (`rule_record.unconfirmed`, 1577), else None. Never a signal the
    never-ignore floors keep (safety, protected, hot) nor a row the
    not-news floor keeps. Never raises."""
    try:
        if resident.never_ignore(signal)[0]:
            return None
        ts = int(signal.get("finding_ts") or 0)
        row = findings_store.get(ts) if ts else None
        if (not row or rule_record.never_held(row)
                or findings_store.not_news_floor(row)
                or rule_record.own_figures(row)):
            # A lock, an alarm, a leak or smoke sensor, a security check,
            # high stakes, critical or protected: shown as the look said.
            # So is a row whose own evidence cites its entity's history or
            # baseline (#1836): it carries the measurement already.
            return None
        source = str(row.get("source") or "")
        record = next((r for r in findings_store.scorecard()
                       if r.get("source") == source), None)
        return record if rule_record.unconfirmed(record) else None
    except Exception as exc:  # noqa: BLE001 — unread holds nothing back
        log.debug("could not read a rule's record: %s", exc)
        return None


def _record_gate(signal: dict, run_ids) -> str:
    """Why a refined row is held rather than shown, or "" (1577): its rule
    is unconfirmed here (`_unconfirmed_record`) and the investigation read
    no measurement (`resident.read_a_measurement` over its tool calls; one
    that cannot be read showed none)."""
    if not signal.get("record_hold"):
        return ""
    record = _unconfirmed_record(signal)
    if record is None:
        return ""
    try:
        for rid in sorted(r for r in run_ids or () if r):
            reads = conversations.tool_reads(engine.CLAUDE_HOME, rid)
            if reads and resident.read_a_measurement(reads.get("tools")):
                return ""
    except Exception as exc:  # noqa: BLE001 — an unread run showed nothing
        log.debug("could not read an investigation's tools: %s", exc)
    return rule_record.unconfirmed_reason(record)


def _resident_stand_down(signal: dict, case: dict, run_ids, now: float) -> str:
    """Why a case is set aside on brAIn's own record, or "" to file it.

    `rule_record.resident_stand_down` reads the Resident's scorecard row;
    while it stands, a case is filed only when its run read a measurement
    (`resident.read_a_measurement` over the transcript's tool calls; one
    that cannot be read showed none). Never a signal the never-ignore
    floors keep, a case the not-news floor keeps (safety, security, a
    leak, smoke or gas sensor, a lock, an alarm, high stakes, critical) or
    one `rule_record.never_held` keeps (a protected entity). Never raises:
    a record that cannot be read holds nothing back.
    """
    try:
        if resident.never_ignore(signal)[0]:
            return ""
        row = {**case, "source": findings_store.RESIDENT_SOURCE}
        if (findings_store.not_news_floor(row)
                or rule_record.never_held(row)):
            return ""
        subjects = _case_subjects(signal, case)
        # A case whose evidence cites its own subject's history, statistics
        # or baseline (#1836) is measured, whichever tools the run called.
        own = findings_store.case_subject(case, str(signal.get("subject")
                                                    or ""))
        if own and rule_record.own_figures(case, own={own}):
            return ""
        # Food, water, heat or security is raised whatever the record says
        # (#1320): a fridge warming was set aside on Wrongs about humidity.
        # The case's own words are read too, only ever to keep it shown
        # (#1478): a freezer's plug or an unnamed probe carries no class
        # that says food.
        if any(corrections.record_floor(
                eid, device_class=_device_class(eid),
                name=str((_NAMES.get(eid) or {}).get("name") or ""))
               for eid in subjects) or corrections.record_floor(
                   "", name=" ".join(str(case.get(k) or "") for k in (
                       "claim", "text", "detail"))):
            return ""
        # The record holds back only what shares an entity, a device or a
        # kind of reading with a report the household marked Wrong.
        about = _wrong_about_same(subjects)
        if not about:
            return ""
        # And it is counted over those reports alone (#1478): three Wrongs
        # about a pipe probe, a room's heat and a remote are no record about a
        # freezer. The same arithmetic, over the answers about this case's
        # entities, their devices and their kind of reading.
        record = rule_record.resident_stand_down(
            findings_store.scorecard(keep=lambda e: _report_shares_subject(
                str(e.get("entity_id") or ""), subjects)), now)
        if record is None:
            return ""
        for rid in sorted(r for r in run_ids or () if r):
            reads = conversations.tool_reads(engine.CLAUDE_HOME, rid)
            if reads and resident.read_a_measurement(reads.get("tools")):
                return ""
        return rule_record.resident_stand_down_reason(record, about)
    except Exception as exc:  # noqa: BLE001 — never the filing's failure
        log.debug("could not read brAIn's own record for a case: %s", exc)
        return ""


def _case_subjects(signal: dict, case: dict) -> list[str]:
    """Every entity a case is about: its own, the signal's subject, and
    each its evidence names."""
    out = [str(case.get("entity_id") or ""), str(signal.get("subject") or "")]
    out += [str(e.get("entity") or "") for e in case.get("evidence") or ()
            if isinstance(e, dict)]
    seen: list[str] = []
    for eid in out:
        if "." in eid and " " not in eid and eid not in seen:
            seen.append(eid)
    return seen


def _report_shares_subject(eid: str, subjects: list[str]) -> bool:
    """Whether a report about ``eid`` is about the same thing as these
    entities (`_wrong_about_same`'s three tests): one of them, on one of
    their devices, or a reading of the same device class.

    Its own name, never `_shares_subject`: that is the card helper
    `_other_cards_block` calls with ``(card, covers)``, and a second
    module-level def under the same name replaced it for every caller —
    so each card run beside another card asked ``card in covers`` and
    ended "unhashable type: 'dict'" (1541, 1542, 1592)."""
    if not eid or not subjects:
        return False
    if eid in subjects:
        return True
    device = str((_NAMES.get(eid) or {}).get("device") or "")
    if device and any(str((_NAMES.get(s) or {}).get("device") or "") == device
                      for s in subjects):
        return True
    klass = _device_class(eid)
    return bool(klass) and any(_device_class(s) == klass for s in subjects)


def _wrong_about_same(subjects: list[str]) -> str:
    """What the household marked Wrong in brAIn's own reports that these
    entities share, said as a person reads it, or "" when nothing is
    shared (#1320). The same entity, else another on its device, else a
    reading of the same kind (its device class)."""
    wrongs = [str(e.get("entity_id") or "")
              for e in past_answers.wrongs_about(
                  findings_store.RESIDENT_SOURCE)]
    if not wrongs or not subjects:
        return ""

    def named(eid: str) -> str:
        return str((_NAMES.get(eid) or {}).get("name") or "") or "it"

    for eid in subjects:
        if eid in wrongs:
            return named(eid)
    for eid in subjects:
        device = str((_NAMES.get(eid) or {}).get("device") or "")
        if not device:
            continue
        for other in wrongs:
            if str((_NAMES.get(other) or {}).get("device") or "") == device:
                return named(other)
    for eid in subjects:
        klass = _device_class(eid)
        if klass and any(_device_class(o) == klass for o in wrongs):
            return f"{klass.replace('_', ' ')} readings"
    return ""


def _entities_read(result: dict) -> set[str] | None:
    """Every entity id the run's TOOL TRAFFIC mentions, or None.

    `parse_case`'s guard is against an INVENTED reading, and the honest
    test is whether the id appears in what the run sent to its tools or got
    back from them. It read the run's final reply text instead — the one
    place the answer under test is written — so a CLI that echoed its JSON
    made every cited id "read" (the guard did nothing), and one answering
    with validated `structured_output` and a sentence of prose read no
    neighbour at all (the guard threw real cases away, logged as "made no
    claim"). The transcript is the engine store's own JSONL, named by the
    session id the run claimed. None when it cannot be found or read.
    """
    session_id = str((result.get("meta") or {}).get("session_id") or "")
    if not session_id:
        return None
    traffic = conversations.tool_traffic(engine.CLAUDE_HOME, session_id)
    if traffic is None:
        return None
    return set(signals_in_area._MEMORY_ENTITY_RE.findall(traffic.lower()))


async def _resident_escalate(case: dict, signal: dict, now: float,
                             thinking: str, read: set[str] | None,
                             replies: list, *, why: str = "",
                             refining: dict | None = None,
                             owner_answers=None) -> dict | None:
    """One stronger run at a case the first one was unsure about.

    `parse_case` only ever sets `escalate` where the run said so AND its
    confidence is under `ESCALATE_CONFIDENCE` AND the stakes are high —
    a run that is unsure about something that does not matter should have
    said `watch`. Past the allowance the case STANDS and its detail says
    it was not escalated, because a claim that was worth filing is worth
    filing at the confidence it has.

    The stronger run is handed the first case and its uncertainty — it was
    handed the same prompt with none of it, which is a re-roll rather than
    a second opinion — and **its no-claim is honoured**: a deliberate empty
    claim returns None and nothing is filed. It used to fall back to the
    unsure case, so the one answer an escalation exists to be able to give
    ("no, that is not right") was the one it could not.
    """
    allowed, reason = LEDGER.allows(_resident_tier(ESCALATE_JOB, thinking),
                                    thinking, now=now)
    if not allowed:
        case["detail"] = (case.get("detail", "") + "\n\nbrAIn was unsure "
                          f"about this and did not look again: {reason}."
                          ).strip()
        return case
    exclude = {str((refining or {}).get(k) or "") for k in ("claim", "text")}
    rows = signals.prompt_rows([signal], now, numbered=False)
    result = await _claude(
        engine.run_analyst,
        resident.investigate_prompt(
            signal,
            await asyncio.to_thread(
                card_runs_area._memory_block, entities=look_context_area._signal_entities(signal),
                query=look_context_area._subject_names(look_context_area._signal_entities(signal))),
            await card_runs_area._house_prompt_block(now),
            await asyncio.to_thread(resident_look_area._open_case_rows, exclude=exclude),
            used_by=look_context_area._used_by_rows(look_context_area._signal_entities(signal)),
            controlled_by=look_context_area._controlled_by_rows(look_context_area._signal_entities(signal)),
            on_device=look_context_area._device_rows(look_context_area._signal_entities(signal))[0],
            identity=look_context_area._identity_rows(look_context_area._signal_entities(signal)),
            weather_line=look_context_area._weather_line(look_context_area._signal_entities(signal), now),
            signal_row=rows[0] if rows else "", why=why, refining=refining,
            prior_case=case, now_line=_now_line(now),
            examples=await asyncio.to_thread(outcomes_area._outcome_examples, [signal], now,
                                             investigating=True),
            situation_line=await asyncio.to_thread(understanding_area._situation_line, now),
            owner_answers=owner_answers),
        await asyncio.to_thread(voice_area._voiced, resident.investigate_system(refining),
                                plain=bool(signal.get("hot"))),
        eff_model(),
        resident.INVESTIGATE_TIMEOUT_S, resident.INVESTIGATE_MAX_TURNS,
        "resident", job=ESCALATE_JOB, schema=resident.CASE_SCHEMA,
        priority=(run_queue.SAFETY if signal.get("hot")
                  else run_queue.SCHEDULED))
    cost = await asyncio.to_thread(_record_usage, result, "resident-escalate")
    LEDGER.record(ESCALATE_JOB, int(cost.get("total") or 0), now,
                  tier=_ran_tier(result, ESCALATE_JOB))
    if not result.get("ok"):
        return case
    answer = _answer(result)
    stronger_read = await asyncio.to_thread(_entities_read, result)
    replies.append((answer, stronger_read))
    if isinstance(answer, dict) and not str(answer.get("claim") or "").strip():
        return None
    if read is None or stronger_read is None:
        both = None
    else:
        both = read | stronger_read
    stronger = resident.parse_case(answer, read_entities=both)
    if stronger is None:
        return case
    stronger["_run_id"] = str((result.get("meta") or {}).get("session_id")
                              or "")
    return stronger


# Which entries of the four live dicts are counts of things that happened:
# the rest are what is true now, a time or a sentence.
def _live_counts() -> dict:
    """`{source: {counter: total since the panel started}}`, for
    `day_counts` to add up by the day."""
    def of(state: dict, *names: str) -> dict:
        return {name: int(state.get(name) or 0) for name in names}
    return {
        "gate": {k: v for k, v in gate.STATE.items()
                 if isinstance(v, int) and k != "last_at"},
        "resident": {
            **of(RESIDENT_STATE, "dropped", "duplicates", "resolved",
                 "stood_down", "refused"),
            **{f"dropped_{why}": int(n or 0) for why, n in
               (RESIDENT_STATE.get("dropped_why") or {}).items()}},
        "safety": of(signals_in_area.SAFETY_STATE, "filed", "repeats", "cleared", "fallback"),
        "followup": of(changes_area.FOLLOWUP_STATE, "looks", "regressed", "deferred",
                       "suggested"),
    }


def _keep_counts() -> None:
    """Add what the counters grew by to today's totals. Never raises."""
    try:
        now = time.time()
        day_counts.add(_live_counts(), f"{_local_now(now):%Y-%m-%d}")
    except Exception as exc:  # noqa: BLE001 — a count, never the tick
        log.debug("could not keep the day's counts: %s", exc)


def _counted_diagnostics() -> dict:
    return day_counts.totals(_live_counts(), f"{_local_now(time.time()):%Y-%m-%d}")


async def _resident_loop() -> None:
    """Watch the house. The one loop in this file that is event-driven.

    The tick is short because a hot signal must not wait out an interval,
    and a tick with an empty queue is one `qsize()` and a comparison. The
    watch list is expired here rather than on a timer of its own: one
    loop, one place a queue is answered for.
    """
    await asyncio.sleep(RESIDENT_FIRST_DELAY_S)
    expired_at = 0.0
    while True:
        _beat("resident")
        try:
            now = time.time()
            if now - expired_at >= 3600:
                expired_at = now
                gone = await asyncio.to_thread(resident.expire, now)
                if gone:
                    log.info("stopped watching %d subject(s) nothing came "
                             "back about", gone)
                aged = await asyncio.to_thread(findings_store.expire_cases,
                                               now)
                if aged:
                    log.info("took %d Resident case(s) nobody answered off "
                             "the list", len(aged))
            await resident_look_area._resident_tick(now)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — never let this kill the loop
            log.debug("resident loop: %s", exc)
        await asyncio.sleep(RESIDENT_TICK_S)


def _resident_diagnostics() -> dict:
    """What the loop is doing, for `/api/diagnostics` and the feed's foot.

    Three things that look identical from every other surface and are not:
    a house with nothing happening, a queue that stopped draining, and a
    loop that is holding everything because a gate said no. Each has its
    own number here.
    """
    pace = resident_look_area._look_pace(time.time())
    return {
        **{k: v for k, v in RESIDENT_STATE.items()},
        # The lane in front of all of it, because "no leak was ever filed"
        # and "the lane is broken" read the same from every other screen.
        "safety": dict(signals_in_area.SAFETY_STATE),
        "parked": len(RESIDENT_PARKED),
        "look_interval_s": RESIDENT_LOOK_S,
        # The looks at ordinary changes: what they came to, and how often
        # they are made for it.
        "ordinary": {**pace["came_to"], "every_s": pace["every_s"]},
        "queue_max": RESIDENT_QUEUE_MAX,
        "watching": len(resident.watched()),
        "ledger": LEDGER.summary(),
        "looks_today": _triage_runs_today(time.time()),
        "looks_per_day": triage.MAX_PER_DAY,
    }
