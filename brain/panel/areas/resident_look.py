"""The Resident's tick and first look: gates, allowances, and what a look decided."""
from __future__ import annotations

import asyncio
import logging
import math
import os
import shutil
import time

import baselines
import began
import budget_lane
import card_ends
import cases
import checks
import corrections
import decision_trail
import device_fault
import engine
import extract_requests
import fact_words
import facts_store
import findings_store
import house_book
import journal
import look_limits
import model_plan
import numfmt
import outcomes
import past_answers
import people
import resident
import rule_record
import run_queue
import same_look
import settings_store
import settled_normal
import signals
import textclip
import triage
import usage_pressure
import usage_store
import wrong_premise

import areas.card_runs as card_runs_area
import areas.dispatch as dispatch_area
import areas.jobs as jobs_area
import areas.look_context as look_context_area
import areas.outcomes as outcomes_area
import areas.replies as replies_area
import areas.resident_cases as resident_cases_area
import areas.schedule as schedule_area
import areas.signals_in as signals_in_area
import areas.status as status_area
import areas.stop_watching as stop_watching_area
import areas.understanding as understanding_area
from areas.options import (
    MEMORY_INBOX_DIR, SHARED_MEMORY_FILE, _answer, _consolidation_running,
)
from areas.common import (
    _FACTS_CTX, _NAMES, _claude, _device_class,
    _house_clock, _local_now, _now_line, _record_usage, _submit_memory,
)
from areas.jobs import (
    LEDGER, MIN_LOOK_SPACING_S, RESIDENT_INFLIGHT, RESIDENT_LOOKED_INTO,
    RESIDENT_LOOK_S, RESIDENT_PARKED, RESIDENT_PENDING, RESIDENT_QUEUE_MAX,
    RESIDENT_SIGNAL_TTL_S, RESIDENT_STATE, RESIDENT_SWEEP_S, SAFETY_SOURCE,
    TRIAGE_STATE, _look_charge, _model_for, _note_step_down, _ran_tier,
    _resident_tier, _seconds_left_today, _triage_runs_today,
)

log = logging.getLogger("brain")


def _drain_extract_requests() -> int:
    """Run the extraction passes the hook left for the panel, as the
    `claude` user, with the environment every Claude run is handed (and so
    the credential `engine.get_auth` picks). A signed-out house starts
    nothing — the pass would only be refused — and leaves the requests to
    age out."""
    if not engine.get_auth():
        return 0
    prefix = (["su-exec", "claude"]
              if os.geteuid() == 0 and shutil.which("su-exec") else [])
    return extract_requests.drain(env=engine._claude_env(), prefix=prefix,
                                  speaker=people.speaker_of)


def _facts_registry() -> dict:
    """`_FACTS_CTX` with what each entity is called, for a fact that says a
    thing by its name (`facts_store.tag_subjects`)."""
    return {**_FACTS_CTX, "names": {eid: str(row.get("name") or "")
                                    for eid, row in dict(_NAMES).items()
                                    if isinstance(row, dict)}}


def _names_of(subject: str) -> list[str]:
    """What the house calls a fact's subject: the entity by its name and its
    device's, a room by the room's. Empty for one nobody has named."""
    if subject.startswith("area:"):
        return [str((_FACTS_CTX.get("areas") or {}).get(subject[5:]) or "")]
    row = _NAMES.get(subject)
    return [str(row.get(k) or "") for k in ("name", "device_name")] \
        if isinstance(row, dict) else []


async def _remember(route: dict, finding: dict | None = None,
                    source: str = "person") -> str:
    """Keep what somebody asked brAIn to remember, and return the line filed,
    or "" when the words held nothing to keep (`fact_words.taught`).

    The one way in for every box the interpreter reads (`interpret`'s
    ``remember``). Typed under a report, the words seldom say which thing they
    are about, so what is filed does: the interpreter's sentence when it names
    it, else the words under its name."""
    subjects = _finding_subjects(finding) if finding else []
    names = [n for s in subjects for n in _names_of(s) if n]
    fact, said = fact_words.taught(route.get("text") or "",
                                   route.get("fact") or "", names)
    if fact:
        await _submit_memory(fact, source=source,
                             subject=subjects[0] if subjects else "",
                             subjects=subjects[1:], said_words=said,
                             asked=str((finding or {}).get("claim")
                                       or (finding or {}).get("text") or ""))
    return fact


def _ingest_facts() -> int:
    try:
        # A registry older than FACTS_REGISTRY_FRESH_S may not list a device
        # added since, so only a fresh one may drop a subject at filing.
        fresh = (bool(_FACTS_CTX["entities"])
                 and time.time() - float(_FACTS_CTX["at"]) < look_context_area.FACTS_REGISTRY_FRESH_S)
        created = facts_store.ingest_inbox(
            MEMORY_INBOX_DIR, MEMORY_INBOX_DIR / "processed",
            known_entities=_FACTS_CTX["entities"], areas=_FACTS_CTX["areas"],
            registry=_facts_registry() if fresh else None)
    except Exception as exc:  # noqa: BLE001
        log.debug("facts ingest failed: %s", exc)
        return 0
    _reconcile_facts()
    return created


def _reconcile_facts(force: bool = False, by_hand: bool = False) -> dict:
    """Make the facts store answer to the document and the registry.

    On the minute, beside the ingest, and straight after the panel's own
    editor saves — the store is what most runs read, and every way a
    person corrects memory (an edit, `brain memory forget`, `clear`,
    `undo`) changes the document. A document that would not read is
    passed as None, which skips the curation half rather than reading
    every fact as gone (`facts_store.reconcile`). ``by_hand`` is the
    editor's save: a person changed the document just now.
    """
    # Asked on both sides of the read: a pass that starts or ends around it
    # leaves the document and its record a moment apart.
    writing = _consolidation_running()
    try:
        document = SHARED_MEMORY_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        document = ""
    except (OSError, UnicodeDecodeError):
        document = None
    fresh = (bool(_FACTS_CTX["entities"])
             and time.time() - float(_FACTS_CTX["at"]) < look_context_area.FACTS_REGISTRY_FRESH_S)
    try:
        return facts_store.reconcile(
            document, MEMORY_INBOX_DIR,
            known_entities=_FACTS_CTX["entities"], registry_fresh=fresh,
            force=force, registry=_facts_registry() if fresh else None,
            by_hand=by_hand, writing=writing or _consolidation_running())
    except Exception as exc:  # noqa: BLE001 — accounting, not a run
        log.debug("facts reconcile failed: %s", exc)
        return {}


def _areas_of(entities) -> list[str]:
    """The rooms these entities are in, by area id, from the last pass."""
    where = _FACTS_CTX.get("entity_areas") or {}
    out: list[str] = []
    for eid in entities or ():
        area = where.get(str(eid or ""))
        if area and area not in out:
            out.append(area)
    return out


def _finding_subjects(finding: dict, limit: int = 4) -> list[str]:
    """What a finding is about, as the facts store's subjects.

    The row's own entity first — a check knows exactly which one — then
    the entities a case says it read, because a Resident row carries no
    `entity_id` (its claim is written for a person, in friendly names)
    and its evidence is the only machine-readable answer to "about what".
    Only strings shaped like an entity id: an evidence row names what was
    read, and a sentence there is not a subject.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    out: list[str] = []
    eid = str(finding.get("entity_id") or "").strip()
    if ha_data.is_entity_id(eid):
        out.append(eid)
    for row in finding.get("evidence") or []:
        if not isinstance(row, dict):
            continue
        ent = str(row.get("entity") or "").strip()
        if ent not in out and ha_data.is_entity_id(ent):
            out.append(ent)
        if len(out) >= limit:
            break
    return out


def _open_case_rows(limit: int = 12, exclude=None, judging=()) -> list[str]:
    """What is already in front of the homeowner, as lines for a prompt.

    The commonest reason a signal is worth nothing is that the house is
    already saying it, so both prompts read this — and it is the CASE list
    rather than the findings list, because a proposal and a guess are just
    as much "already said" as a problem is.

    ``exclude`` is the claims to leave out: an investigation sent to look
    at a row must not be told that row is something it may not claim.
    ``judging`` is the ids of the findings a look is about to judge: a row on
    screen that is still waiting for its look is not news about itself.
    """
    own = {f"f:{int(ts)}" for ts in judging if ts}
    drop = {str(e) for e in (exclude or ()) if e}
    try:
        # Every kind and every store, chores and proposals included: an
        # accepted chore and a suggestion on the Proposals tab are off the
        # feed and are still something the house has already said.
        rows = cases.list_cases("open", kinds=cases.KINDS,
                                stores=cases.STORES)
    except Exception as exc:  # noqa: BLE001 — a prompt section, not the run
        log.debug("could not list the open cases: %s", exc)
        return []
    rows = [c for c in rows if c.get("claim") not in drop
            and str(c.get("id") or "") not in own]
    out = []
    for c in rows[:limit]:
        # The entity rides after the claim, because "already said" is a
        # question about the SAME device: a run handed only the sentence
        # could not tell a second card about the hall sensor from a first
        # card about the landing one. The claim is what is clipped, so the
        # id — the half that answers it — always survives the cap.
        eid = str(c.get("entity_id") or "").strip()
        tail = f" — {eid}" if eid else ""
        # A finding's id leads its line, so a look that says a row repeats
        # it names it by the id (`same_as`), never in prose
        # that would point at nothing on screen (#790).
        cid = str(c.get("id") or "")
        lead = f"{cid} " if cid.startswith("f:") else ""
        out.append(textclip.clip(f"{lead}[{c['kind']}] {c['claim']}",
                                 160 - len(tail)) + tail)
    return out


def _resident_absorb(now: float) -> None:
    """Drain the queue into the pending list, and hold it to its cap.

    The list holds THINGS to look at, not copies of them: live signals are
    folded by kind and subject as they arrive (`signals.dedupe` with no
    window, the repeats summed onto the newest), so a subject that changes
    every ten minutes through a day of held looks is one row saying how
    many times, where it was one row per change and filled the list toward
    its cap with a few subjects (#665). A row a rule filed is never folded:
    two rules about one sensor are two rows the store already told apart.

    What leaves without a look is counted by why (`_resident_drop`): a day
    old first, then — over the cap — the LEAST SALIENT live non-hot signal,
    oldest first among equals, and never a row a rule filed while a live
    signal is left to take. Hot is spared because hot is what makes a look
    happen at all — a cap that could drop the reason for the look would be
    the cap answering the question the look was called to answer — and a
    pending list that is nothing but hot signals is a house with one fault
    rather than five hundred, so past the cap there the least salient goes
    anyway and the count says so.
    """
    while True:
        try:
            RESIDENT_PENDING.append(jobs_area.RESIDENT_QUEUE.get_nowait())
        except asyncio.QueueEmpty:
            break
    # A signal is evidence about a moment, and a day-old moment is not
    # evidence about this afternoon. Dropped rather than judged, because
    # the look's whole answer would be "this already happened" — and
    # counted, because a queue that silently discards is one nobody can
    # trust, which is `eventbus.stats`' rule one tier up. Before the fold,
    # so a stale copy cannot ride a fresh one's timestamp past its day.
    stale = [s for s in RESIDENT_PENDING
             if now - float(s.get("seen_at") or now) > RESIDENT_SIGNAL_TTL_S]
    for row in stale:
        RESIDENT_PENDING.remove(row)
    _resident_drop("stale", len(stale))
    # Folded, not dropped: the repeats ride on the one that is kept, so
    # nothing the look would have read is lost and nothing is counted.
    # `hot`, `safety` and `protected` survive any member of the fold.
    filed = [s for s in RESIDENT_PENDING if s.get("finding_ts")]
    live = [s for s in RESIDENT_PENDING if not s.get("finding_ts")]
    if live:
        RESIDENT_PENDING[:] = filed + signals.dedupe(live, window_s=math.inf)
    while len(RESIDENT_PENDING) > RESIDENT_QUEUE_MAX:
        # A row a rule filed is never the victim while ANY live signal can
        # be, hot included: it is already in the store with a deadline, and
        # dropping it only spends the next sweep offering it again behind
        # the same cap. Hot is spared among the live ones while a cool one
        # is left, because hot is what makes a look happen at all.
        live = [s for s in RESIDENT_PENDING if not s.get("finding_ts")]
        pool = ([s for s in live if not s.get("hot")] or live
                or RESIDENT_PENDING)
        victim = min(pool,
                     key=lambda s: (float(s.get("salience") or 0.0),
                                    -float(s.get("seen_at") or 0.0)))
        RESIDENT_PENDING.remove(victim)
        _resident_drop("cap")
    RESIDENT_STATE["queue_len"] = len(RESIDENT_PENDING)
    RESIDENT_STATE["hot_pending"] = sum(
        1 for s in RESIDENT_PENDING if s.get("hot"))


def _resident_drop(why: str, count: int = 1) -> None:
    """Count what left the pending list without a look, and why."""
    if count <= 0:
        return
    RESIDENT_STATE["dropped"] = int(RESIDENT_STATE.get("dropped") or 0) + count
    whys = RESIDENT_STATE.get("dropped_why")
    if not isinstance(whys, dict):
        whys = RESIDENT_STATE["dropped_why"] = {}
    whys[why] = int(whys.get(why) or 0) + count


def _resident_prune_settled(offered_before: set[int],
                            still_waiting: set[int]) -> int:
    """Drop filed rows that stopped waiting for a look while they queued.

    A row a person marked fixed, dismissed or removed — or one a later pass
    cleared — sat on the pending list until a look reached it, and a look
    over a settled row is a paid answer to nothing. Only rows offered
    BEFORE the store was read are judged here (`offered_before`), because
    a producer may file and offer between that read and this call, and
    such a row is not in `still_waiting` for that reason alone. A row in a
    look's hands, or looked into, is not this sweep's to drop.
    """
    busy = RESIDENT_INFLIGHT | RESIDENT_LOOKED_INTO
    gone = [s for s in RESIDENT_PENDING
            if s.get("finding_ts")
            and int(s["finding_ts"]) in offered_before
            and int(s["finding_ts"]) not in still_waiting
            and int(s["finding_ts"]) not in busy]
    for row in gone:
        RESIDENT_PENDING.remove(row)
    _resident_drop("resolved", len(gone))
    if gone:
        log.info("the Resident dropped %d queued finding(s) settled while "
                 "they waited", len(gone))
    return len(gone)


def _resident_gate(settings: dict) -> str:
    """Why no run may be spawned right now, or "".

    The gates every unattended Claude run answers to:
    a credential, the automatic switch, the usage-limit pause and the
    budget. One function, asked by every producer that starts a run on its
    own, so a gate added here reaches all of them. Failing one HOLDS the
    batch rather than surfacing it, which is the opposite of what the
    retired triage drain did with the same gates — and deliberately: triage was about to hide a row, where this is about to
    look at one and the row is on `triaging` either way. `triage.STALE_S`
    is what makes the wait bounded, and the sweep at the top of every pass
    is what makes it visible.
    """
    if not engine.get_auth():
        return "there is no Claude credential"
    if not settings.get("auto_enabled"):
        return "automatic runs are paused"
    return _spend_hold(settings)


# `_spend_hold`'s excuse when the owner's own budget is what stopped the
# runs (rather than the account), which the reserved looks are kept for.
BUDGET_SPENT = "the session usage budget is spent"


def _reserve_open(settings: dict, now: float) -> bool:
    """Whether a reserved look may run while the owner's budget is spent
    (`budget_lane.RESERVED_LOOKS`): the budget is the hold, the account
    itself still takes runs (its own figure is under its limit, and no
    run was refused for it), and the window still holds one."""
    if budget_lane.reserve_left(RESIDENT_STATE.get("reserved_at"), now) <= 0:
        return False
    if schedule_area._rate_limited_now():
        return False
    try:
        state = usage_store.budget_state(settings, now=now)
    except Exception as exc:  # noqa: BLE001 — unread keeps nothing back
        log.debug("could not read the budget: %s", exc)
        return False
    return bool(state.get("blocked")) and not (
        state.get("source") == "account"
        and float(state.get("used_percent") or 0.0) >= 100.0)


def _on_safety_lane(signal: dict) -> bool:
    """A signal about a lock, an alarm, a door, a leak, smoke or CO
    (`budget_lane.on_safety_lane`), or a tripped safety sensor."""
    subject = str(signal.get("subject") or "")
    return bool(signal.get("safety")) or signals_in_area._is_safety_signal(signal) or \
        budget_lane.on_safety_lane(subject, _device_class(subject))


def _spend_hold(settings: dict) -> str:
    """`_resident_gate`'s two spending gates, or "": the account's usage
    limit and the owner's budget. Its own function so the budget lane
    (`_budget_lane`) can tell a hold for budget from a paused house."""
    # The usage-limit pause, in EVERY budget mode (#1309). It was asked only
    # under "No limit", on the belief that a percentage budget always stops
    # first; it does not (a weekly window, an estimate, another device on
    # the account), and a house on a percentage budget had the card
    # scheduler resting until the reset while the Resident went on starting
    # runs the account refused, about one a minute. The account refusing is
    # a fact about the account, not about the budget the owner chose. The
    # first refused run sets it (`_journal_rate_listener`) and it lifts on
    # its own; a press never comes through here.
    until = schedule_area._rate_limited_now()
    if until:
        return ("Claude's usage limit was reached; automatic runs resume at "
                + _house_clock(until))
    try:
        if usage_store.budget_state(settings)["blocked"]:
            return BUDGET_SPENT
    except Exception as exc:  # noqa: BLE001 — a budget that cannot be read
        # must not stop the cheap tier: `budget_state` already falls back
        # to an estimate, and a look is the half the plan spends freely.
        log.debug("could not read the budget: %s", exc)
    return ""


# The budget lane (`budget_lane.py`): while the Resident's looks are held
# for budget, the held signals about food storage, water and security are
# checked by rule, at most once per look interval (a held batch is asked
# every tick), and one notice says so for the whole pause (#1942).
BUDGET_LANE_STATE: dict = {"last_at": 0.0, "seen": {}, "tripped_ids": set(),
                           "resume_swept": False, "tripped": 0,
                           "notices": 0, "last_error": ""}


async def _budget_lane(settings: dict, excuse: str,
                       now: float, pending: list[dict] | None = None
                       ) -> list[dict]:
    """Check the held batch by rule when the hold (``excuse``) is for
    budget — not a paused house or a missing credential. Spends no
    run and takes no action: it files through `triage.gate`, marks what it
    filed as not looked at (which is true), and announces it the way the
    stale sweep does. ``pending`` is the held signals (all of the pending
    list unless a reserved look is taking the safety lane's). Never raises;
    returns what it surfaced."""
    if now - float(BUDGET_LANE_STATE["last_at"] or 0.0) < RESIDENT_LOOK_S:
        return []
    BUDGET_LANE_STATE["last_at"] = now
    BUDGET_LANE_STATE["resume_swept"] = False
    try:
        why = await asyncio.to_thread(_spend_hold, settings)
        if not why or why != excuse:
            return []
        surfaced = await asyncio.to_thread(
            _budget_lane_file, list(RESIDENT_PENDING if pending is None
                                    else pending), why, now)
        BUDGET_LANE_STATE["last_error"] = ""
    except Exception as exc:  # noqa: BLE001 — the hold stands either way
        BUDGET_LANE_STATE["last_error"] = str(exc)[:200]
        log.warning("the budget lane failed: %s", exc)
        return []
    if surfaced:
        await dispatch_area._announce_findings([f for f in surfaced
                                  if f.get("status") != "held"])
    return surfaced


def _unusual_held() -> bool:
    """Whether the household's answers hold `base.unusual` back
    (`rule_record.holds` over its scorecard row), which the budget lane's
    measured trips answer to as well (#1938). Unreadable holds nothing."""
    try:
        row = next((r for r in findings_store.scorecard()
                    if isinstance(r, dict)
                    and r.get("source") == "check:base.unusual"), None)
        return bool(row) and rule_record.holds(row)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read base.unusual's record: %s", exc)
        return False


# The outdoor soil-moisture sensors (`checks.baseline.soil_moisture`) and
# when it last rained (`checks.baseline.last_rain`, plus ``name``), as the
# last checks pass read them; empty until one has, which explains nothing.
_SOIL_SENSORS: set[str] = set()
_RAIN: dict = {}


def _soil_after_rain(now: float) -> dict[str, str]:
    """``{soil sensor: why}`` while it has rained lately: the last checks
    pass's reading, or a weather entity reading a rain condition now
    (`findings_store.LIVE_STATES`, kept current by the bus)."""
    if not _SOIL_SENSORS:
        return {}
    rain = dict(_RAIN)
    for eid, row in (findings_store.LIVE_STATES or {}).items():
        if (str(eid).startswith("weather.") and isinstance(row, dict)
                and str(row.get("state") or "")
                in checks.baseline.RAIN_CONDITIONS):
            rain = {"at": now, "source": eid,
                    "name": (_NAMES.get(eid) or {}).get("name") or ""}
            break
    why = checks.baseline.rain_said(rain, now)
    return {e: why for e in _SOIL_SENSORS} if why else {}


def _budget_lane_file(pending: list[dict], why: str, now: float) -> list[dict]:
    """`_budget_lane`'s store half, in a thread."""
    store = baselines.load()
    tz, _name = baselines.house_timezone()
    # Each thermometer in the unit the owner said it reports in (#2239).
    names = {**_NAMES, **{
        eid: {**(_NAMES.get(eid) or {}),
              "unit": stop_watching_area._owner_unit(eid, str((_NAMES.get(eid) or {})
                                           .get("unit") or ""))}
        for eid in stop_watching_area.OWNER_UNITS}}
    bands = store.get("entities") or {}
    bands = {**bands, **{
        eid: stop_watching_area._owner_baseline(eid, bands[eid], str(
            (_NAMES.get(eid) or {}).get("unit") or ""))
        for eid in stop_watching_area.OWNER_UNITS if eid in bands}}
    found = budget_lane.check(
        pending, bands, names,
        findings_store.LIVE_STATES, baselines.hour_of_week(now, tz),
        unusual_held=_unusual_held(), after_rain=_soil_after_rain(now))
    # A freezer with a card of its own (`safety.food_warm`) needs no second
    # one from here while that one tells a worse reading itself, and one this
    # lane filed before it goes.
    food = signals_in_area._telling_cards("safety.food_warm")
    found["inside"] += [t for t in found["trips"] if t["entity"] in food]
    found["trips"] = [t for t in found["trips"] if t["entity"] not in food]
    if found.get("explained"):
        decision_trail.note_many([{
            "kind": "explained", "subject": row["entity"],
            "check": "budget.tripped", "reason": row["why"],
            "text": budget_lane.trip_text({**row, "kind": budget_lane.WATER})}
            for row in found["explained"]], now)
    trips = [budget_lane.trip_row(t) for t in found["trips"]]
    rows = list(trips)
    local = _local_now(now)
    # ONE notice for the pause, whatever kinds it covers (#1942): what this
    # pause has read so far, by kind, so a later pass that read more kinds
    # refreshes the notice rather than filing another.
    seen = BUDGET_LANE_STATE["seen"]
    for kind, ids in (found["seen"] or {}).items():
        have = seen.setdefault(kind, [])
        have.extend(e for e in ids if e not in have)
    BUDGET_LANE_STATE["tripped_ids"].update(t["entity"] for t in found["trips"])
    notice = []
    if seen:
        notice = [budget_lane.notice_row(
            seen, len(BUDGET_LANE_STATE["tripped_ids"]), why, local)]
        rows += notice
    before = {findings_store.normalize(f.get("text") or "")
              for f in findings_store.list_all("live")
              if f.get("source") == budget_lane.NOTICE_SOURCE}
    created = findings_store.add_many(triage.gate(rows)) if rows else []
    if notice and findings_store.normalize(notice[0]["text"]) not in before:
        BUDGET_LANE_STATE["notices"] += 1
    if trips or notice:
        findings_store.refresh_details(trips + notice)
    # A trip whose reading is back inside its band is over; one about an
    # entity this pass did not read stays.
    back = {findings_store.normalize(t) for row in found["inside"]
            for t in budget_lane.titles_for(row)}
    live = {findings_store.normalize(f.get("text") or "")
            for f in findings_store.list_all("live")
            if f.get("source") == budget_lane.TRIP_SOURCE}
    findings_store.clear_resolved(
        {budget_lane.TRIP_SOURCE},
        (live - back) | {findings_store.normalize(r["text"]) for r in trips})
    BUDGET_LANE_STATE["tripped"] += sum(
        1 for c in created if c.get("source") == budget_lane.TRIP_SOURCE)
    trips_filed = [c for c in created
                   if c.get("source") == budget_lane.TRIP_SOURCE]
    # The notice is a note (open on filing, nothing for a look to judge).
    # A trip is shown as nothing having looked at it, which is true, and its
    # step stays on the card (a reason there would read as a look's
    # conclusion and hide the step).
    notes = [c for c in created if c.get("source") != budget_lane.TRIP_SOURCE]
    if not trips_filed:
        return notes
    return notes + findings_store.record_triage(
        {int(c["ts"]): ("untriaged", triage.UNJUDGED)
         for c in trips_filed}, "", now)


def _budget_lane_resumed() -> int:
    """The looks are running again: the pause's notice goes (#1942), and
    the next pause starts its own count. Trips stay: each is a reading,
    and its own row ends when the reading is back or a look judges it.
    Never raises; returns how many notices it cleared."""
    if not (BUDGET_LANE_STATE["seen"] or BUDGET_LANE_STATE["tripped_ids"]
            or not BUDGET_LANE_STATE["resume_swept"]):
        return 0
    BUDGET_LANE_STATE["seen"] = {}
    BUDGET_LANE_STATE["tripped_ids"] = set()
    BUDGET_LANE_STATE["resume_swept"] = True
    try:
        return len(findings_store.clear_resolved(
            {budget_lane.NOTICE_SOURCE, budget_lane.OLD_NOTICE_SOURCE},
            set()))
    except Exception as exc:  # noqa: BLE001 — a notice left is not harm
        log.debug("could not clear the pause notice: %s", exc)
        return 0


async def _resident_stale_sweep(now: float) -> list[dict]:
    """Rows left mid-look past the hour, shown as they are.

    The one thing this loop must not be able to do is leave a problem
    nobody is ever shown, and a gate that holds a batch is exactly how that
    would happen: the rows stay `triaging`, the queue grows, and nothing
    says so. `triage.STALE_S` is best read here as the longest a finding
    may be invisible, and the sentence on the card is `triage.UNJUDGED`
    rather than one this file invented — one vocabulary, because six copies
    is six chances for one of them to stop saying that nothing looked.
    """
    stale = await asyncio.to_thread(findings_store.stale_triaging,
                                    now - triage.STALE_S)
    if not stale:
        return []
    log.warning("the Resident left %d finding(s) unjudged for over %ds; they "
                "are being shown as they were filed", len(stale),
                int(triage.STALE_S))
    return await asyncio.to_thread(
        findings_store.record_triage,
        {ts: ("untriaged", triage.UNJUDGED) for ts in stale}, "", now)


async def _resident_tick(now: float) -> dict:
    """One pass of the attention loop. Returns what it did, for a test.

    Factored out of the loop so it can be driven directly, and guarded
    SYNCHRONOUSLY before the first await — `start_auth_check`'s rule, for
    its reason: `create_task` and `await` both only schedule, so two ticks
    in one turn would each read a flag their own call has not set yet and
    both spawn a run over the same batch.
    """
    if RESIDENT_STATE["running"]:
        return {"skipped": "a look is already in flight"}
    RESIDENT_STATE["running"] = True
    try:
        return await _resident_pass(now)
    except Exception as exc:  # noqa: BLE001 — the loop outlives a pass, and
        # a pass that fell over must not stop the house being watched.
        RESIDENT_STATE["last_error"] = str(exc)[:200]
        log.warning("the Resident's pass failed: %s", exc)
        return {"error": str(exc)[:200]}
    finally:
        RESIDENT_STATE["running"] = False


async def _resident_pass(now: float) -> dict:
    """`_resident_tick` with the in-flight guard already held."""
    surfaced: list[dict] = []
    if now - float(RESIDENT_STATE["last_sweep_at"] or 0.0) >= RESIDENT_SWEEP_S:
        RESIDENT_STATE["last_sweep_at"] = now
        surfaced = await _resident_stale_sweep(now)
        if surfaced:
            await dispatch_area._announce_findings(
                [f for f in surfaced if f["status"] != "held"])
        # Every producer's rows, not just the pass that filed them — the
        # study inbox, a chat's side channel and a tab fetch all file
        # through the gate and none of them runs a checks pass, so a drain
        # that could only read its own caller's rows would leave theirs
        # waiting for hours. `awaiting_triage` is oldest first, which is
        # what makes the batch cap honest: a row that did not fit is at the
        # front of the next one. `run_checks` hands its own rows over the
        # moment it files them, so a pass does not wait on this minute.
        await _file_device_faults(now)
        offered_before = signals_in_area._pending_finding_ts()
        waiting = await asyncio.to_thread(findings_store.awaiting_triage)
        # …and the rows silence surfaced, so a look can still give them the
        # verdict they never had: the pending list is in memory, and a
        # restart after the stale sweep otherwise left a row saying nothing
        # had looked at it for good (`findings_store.late_verdict_welcome`).
        # No window on the FILING (reports #82): a row on the list that says
        # nothing looked is offered until a look answers, however long ago
        # it was filed.
        shown_unjudged = await asyncio.to_thread(findings_store.unjudged_open)
        _resident_prune_settled(
            offered_before,
            {int(r.get("ts") or 0) for r in waiting + shown_unjudged})
        signals_in_area._offer_findings(waiting + shown_unjudged, now)
    _resident_absorb(now)
    out = {"looked": False, "surfaced": len(surfaced),
           "queue": len(RESIDENT_PENDING)}

    since = now - float(RESIDENT_STATE["last_look_at"] or 0.0)
    hot = RESIDENT_STATE["hot_pending"] > 0
    # Past `triage.HOT_LOOKS_PER_DAY` only a tripped safety sensor may pull
    # a look forward: hot looks a minute apart can otherwise spend the
    # day's allowance by mid-morning, and every row filed after that waits
    # out the hour and is shown as if nothing had looked at it.
    # And a pull-forward is spent only out of looks the TIMER will not need
    # before midnight (`triage.hot_look_allowed`): the share alone let hot
    # looks and the timer together reach `MAX_PER_DAY` by late morning, and
    # every row filed after that waited for tomorrow (reports #82).
    if hot and not triage.hot_look_allowed(
            _triage_runs_today(now),
            triage.timer_looks_left(_seconds_left_today(now), RESIDENT_LOOK_S)):
        hot = any(sig.get("safety") and sig.get("hot")
                  for sig in RESIDENT_PENDING)
    # The timer, or a hot signal that has waited out the floor. `hot` is
    # the one thing a signal may cause by itself, and `MIN_LOOK_SPACING_S`
    # is what stops a house producing them in a burst looking once per
    # leak sensor.
    look_due = bool(RESIDENT_PENDING) and (
        since >= RESIDENT_LOOK_S or (hot and since >= MIN_LOOK_SPACING_S))
    if not look_due and not RESIDENT_PARKED:
        return out

    settings = await asyncio.to_thread(settings_store.load)
    excuse = _resident_gate(settings)
    # The owner's budget is spent and the account still takes runs: a lock,
    # an alarm, a door, a leak, smoke or CO still gets a look, out of a
    # small reserve (`budget_lane.RESERVED_LOOKS`), and everything else
    # waits for the budget as before.
    reserved = bool(
        look_due and excuse == BUDGET_SPENT
        and any(_on_safety_lane(s) for s in RESIDENT_PENDING)
        and await asyncio.to_thread(_reserve_open, settings, now))
    if excuse:
        held = [s for s in RESIDENT_PENDING
                if not (reserved and _on_safety_lane(s))]
        # Food storage, water and security are checked by rule before
        # anything leaves the queue, and the household is told the look was
        # skipped (only when the hold is for budget).
        await _budget_lane(settings, excuse, now, pending=held)
        settled = await _settle_held(now)
        held = [s for s in held if id(s) not in settled]
        # The batch waits. Said once per reason rather than every tick, or
        # a paused house writes the same line twelve times a minute.
        if RESIDENT_STATE.get("last_error") != excuse:
            RESIDENT_STATE["last_error"] = excuse
            log.info("the Resident is holding %d signal(s): %s",
                     len(held), excuse)
        # And on the trail, one line per subject per hour however many
        # ticks it waits (`decision_trail.MERGE_S`): "why didn't you tell
        # me" on a paused house is answered by THIS, in these words.
        # A change `_settle_held` has not read yet is not held: it may be
        # one no look would have been asked about.
        read_to = float(RESIDENT_STATE.get("held_settled_at") or 0.0)
        decision_trail.note_many(replies_area._signal_decisions(
            [s for s in held if s.get("finding_ts") or _on_safety_lane(s)
             or float(s.get("seen_at") or 0.0) <= read_to][:50],
            "gate_hold", excuse))
        if not reserved:
            return {**out, "held": excuse}
    else:
        RESIDENT_STATE["last_error"] = ""
        # Looks run again: the pause's notice goes with the pause (#1942).
        await asyncio.to_thread(_budget_lane_resumed)

    thinking = str(settings.get("thinking") or model_plan.DEFAULT_THINKING)
    if RESIDENT_PARKED and not reserved:
        drained = await resident_cases_area._resident_investigations([], now, settings, thinking)
        out["parked_ran"] = drained["ran"]
    if not look_due:
        return out
    # A list that is nothing but ordinary changes, and few enough for one
    # look, waits longer while looks at those come to little (`_look_pace`),
    # and a reading that has just left its usual range is not on it yet
    # (`_still_waiting`). Asked after the gate, so a paused house is still
    # checked by rule on the timer.
    await asyncio.to_thread(signals_in_area._bands, now)      # read off the loop, for `now`
    if not hot:
        every = (await asyncio.to_thread(_look_pace, now))["every_s"]
        ready = [s for s in RESIDENT_PENDING if not signals_in_area._still_waiting(s, now)]
        if not ready or (since < every and len(ready)
                         <= resident.next_batch_limit(
                             RESIDENT_STATE.get("batch_limit"))
                         and all(signals_in_area._ordinary(s, now) for s in ready)):
            return out

    # One clock up from the batch cap, and it is `triage.MAX_PER_DAY`
    # because the first look IS what triage was: a day that has spent its
    # runs waits for tomorrow, and the stale sweep above is the promise
    # that the rows are still shown. A tripped safety sensor is not held
    # by it — the lane has already filed and sent that one, so what a look
    # adds is context, and a day of looks spent on something else must not
    # be the reason a leak's context waits until midnight.
    safety_waiting = any(sig.get("safety") and sig.get("hot")
                         for sig in RESIDENT_PENDING)
    if _triage_runs_today(now) >= triage.MAX_PER_DAY and not safety_waiting:
        RESIDENT_STATE["last_error"] = "the day's looks are spent"
        _resident_held(now)
        await _settle_held(now)
        if not TRIAGE_STATE.get("capped_said"):
            TRIAGE_STATE["capped_said"] = True
            log.warning("the Resident has spent its %d looks for today; %d "
                        "signal(s) wait for tomorrow", triage.MAX_PER_DAY,
                        len(RESIDENT_PENDING))
        return {**out, "held": "the day's looks are spent"}
    TRIAGE_STATE["capped_said"] = False

    # The look's tier: the one the dial or a typed model put it on while
    # that allowance lasts, then its planned (cheap) tier, which no counter
    # stops (`resident.look_tier`, #661). Only when even that may not run
    # is the look held. What it is charged to is `_look_charge`'s.
    wanted, charge = _look_charge(thinking)
    tier, why = resident.look_tier(
        LEDGER, wanted, thinking, now=now,
        investigate_tier=_resident_tier(resident.JOB_INVESTIGATE, thinking))
    if not tier:
        RESIDENT_STATE["last_error"] = why
        _resident_held(now)
        await _settle_held(now)
        return {**out, "held": why}
    _note_step_down("looks_stepped_down", "the Resident's looks", tier, why)
    if reserved:
        RESIDENT_STATE["reserved_at"] = [
            t for t in RESIDENT_STATE.get("reserved_at") or ()
            if now - float(t) < budget_lane.RESERVED_WINDOW_S] + [now]
        log.info("the budget is spent; a reserved look judges %d safety "
                 "change(s)", sum(1 for s in RESIDENT_PENDING
                                  if _on_safety_lane(s)))
    return await _resident_look(now, settings, thinking, len(surfaced),
                                tier="" if tier == wanted else tier,
                                charge=charge if tier == wanted != charge else "",
                                only=_on_safety_lane if reserved else None)


# Checks waiting for the next usage window (`_pressure_order`), by name,
# for the health card; empty while the window is not nearly spent.
DEFERRED_CHECKS: dict = {"names": [], "why": "", "at": 0.0}


def _pressure_order(rows: list[dict], now: float):
    """``(rows to run in order, deferred)`` while the usage window is
    nearly spent, else ``(None, [])`` and the batch is chosen as always
    (`usage_pressure`). Never raises: unread is not nearly spent."""
    try:
        why = usage_pressure.tight(
            usage_store.budget_state(settings_store.load(), now=now),
            journal.standing_refusals(usage_pressure.RECENT_REFUSAL_S / 3600, now,
                                      baselines.house_timezone()[0]), now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the usage window: %s", exc)
        why = ""
    if not why:
        DEFERRED_CHECKS.update(names=[], why="", at=0.0)
        return None, []
    ordered, deferred = usage_pressure.order(
        rows, findings_store.scorecard(), now)
    names = sorted({checks.title_for(usage_pressure.check_id(r))
                    for r in deferred})
    if names and names != DEFERRED_CHECKS["names"]:
        log.info("%s; %d row(s) from checks never confirmed wait for the "
                 "next window: %s", why, len(deferred), ", ".join(names))
        tz, _name = baselines.house_timezone()
        usage_pressure.note_deferred(now, names, tz=tz)
    DEFERRED_CHECKS.update(names=names, why=why, at=now)
    return ordered, deferred


# What the looks at ordinary changes came to (`resident.Ledger.ordinary`)
# and how often they are made for it, read again hourly.
LOOK_PACE: dict = {"at": 0.0, "every_s": 0.0, "came_to": {}}
LOOK_PACE_S = 3600


def _look_pace(now: float) -> dict:
    """`LOOK_PACE`: ``every_s`` is the seconds between looks at a list of
    nothing but ordinary changes."""
    if not 0 <= now - float(LOOK_PACE["at"]) < LOOK_PACE_S:
        came_to = _looks_came_to(now)
        LOOK_PACE.update(at=now, came_to=came_to, every_s=look_limits.look_every(
            RESIDENT_LOOK_S, came_to))
    return LOOK_PACE


def _looks_came_to(now: float) -> dict:
    """`Ledger.ordinary`, with the cards the household said were right.
    Never raises: unread is no record, which keeps the full pace."""
    try:
        right = {str(e.get("key") or "")
                 for e in findings_store.settled_listing()
                 if e.get("kind") in findings_store.RIGHT_KINDS}
        return LEDGER.ordinary(right, now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read what the looks came to: %s", exc)
        return {}


def _resident_held(now: float) -> None:
    """The looks are being held by an allowance: keep when that began."""
    if not RESIDENT_STATE.get("held_since"):
        RESIDENT_STATE["held_since"] = now


async def _settle_held(now: float) -> set[int]:
    """While no look may run: what a look would never have been asked about
    leaves the queue with its own reason (`signals_in._settled_moves`)
    instead of waiting in it. Arithmetic, no run, at most once per
    `RESIDENT_LOOK_S` (which is also how often `_COLD_SEEN` is told a
    reading). Returns the ids of the signals that left."""
    if now - float(RESIDENT_STATE.get("held_settled_at") or 0.0) < RESIDENT_LOOK_S:
        return set()
    RESIDENT_STATE["held_settled_at"] = now
    live = [s for s in RESIDENT_PENDING if not s.get("finding_ts")]
    if not live:
        return set()
    kept, why = await asyncio.to_thread(
        signals_in_area._settled_moves, live, now,
        await signals_in_area._controlled_holds(live, now))
    gone = {id(s) for s in live} - {id(s) for s in kept}
    RESIDENT_PENDING[:] = [s for s in RESIDENT_PENDING if id(s) not in gone]
    for kind, count in why.items():
        _resident_drop(kind, count)
    RESIDENT_STATE["queue_len"] = len(RESIDENT_PENDING)
    RESIDENT_STATE["hot_pending"] = sum(
        1 for s in RESIDENT_PENDING if s.get("hot"))
    return gone


async def _resident_look(now: float, settings: dict, thinking: str,
                         surfaced: int, tier: str = "",
                         charge: str = "", only=None) -> dict:
    """One first look: build the batch, spend one cheap run, act on it.

    `tier` is a tier to run on in place of the planned one, when the
    allowance of the tier the dial or a typed model chose is spent
    (`resident.look_tier`); "" runs the look as planned. `charge` is the
    tier the ledger is charged in place of the one it ran on: the planned
    tier, for a look only the owner's model option promoted (#630).
    ``only`` limits the batch to the signals it accepts (a reserved look's
    safety lane, `_on_safety_lane`); the rest stay pending, untouched."""
    kept_back = [s for s in RESIDENT_PENDING
                 if (only and not only(s)) or signals_in_area._still_waiting(s, now)]
    if kept_back:
        waiting = {id(s) for s in kept_back}
        RESIDENT_PENDING[:] = [s for s in RESIDENT_PENDING
                               if id(s) not in waiting]
    # Deduped, EXCEPT for the rows a rule filed. `signals.dedupe` folds by
    # `(kind, subject)`, and two different checks about one sensor are two
    # rows the store already deduped by text — folding them here would
    # judge one and leave the other to the stale sweep an hour later.
    filed = [s for s in RESIDENT_PENDING if s.get("finding_ts")]
    live = signals.dedupe([s for s in RESIDENT_PENDING
                           if not s.get("finding_ts")])
    # A watched subject re-enters the look on NEW EVIDENCE and never on the
    # clock, because a timer buys the
    # identical answer over the identical data on somebody else's money.
    # What a watch holds back leaves the pending list: it has been judged,
    # and keeping it would re-offer it on every tick for a fortnight.
    #
    # A row a rule FILED is exempt: it is already on the list in `triaging`,
    # and withholding it only left it there until the stale sweep surfaced
    # it an hour later under `triage.UNJUDGED` — "nothing looked at this",
    # about a subject a look had deliberately decided to watch. What a
    # watch holds back is COUNTED onto the watch (`note_withheld`), which is
    # what lets three separate nights re-open it.
    # A reading inside its usual range, one a house rule calls normal, or a
    # move earlier looks already let go twice is no question for a model
    # (#2043): it leaves the pending list here, on the trail, before the
    # watch counts it as an occurrence. Every live reading kept carries how
    # far out it was (`sigmas`), which the look's verdict row records.
    if live:
        live, settled_off = await asyncio.to_thread(
            signals_in_area._settled_moves, live, now, await signals_in_area._controlled_holds(live, now))
        live, waiting, gone = await signals_in_area._outside_long_enough(live, now)
        kept_back += waiting
        if gone:
            await asyncio.to_thread(decision_trail.note_many, replies_area._signal_decisions(
                gone, "dismissed", signals_in_area.ALREADY_LET_GO), now)
            settled_off["dismissed"] = (settled_off.get("dismissed", 0)
                                        + len(gone))
        for kind, count in settled_off.items():
            _resident_drop(kind, count)
    ready, watched_off = list(filed), []
    # One read of the watch list for the whole pending list: nothing in
    # this loop writes it, and a busy house's list is hundreds long.
    watching = resident.watched() if live else {}
    for row in live:
        (ready if resident.rejudge_due(row, now, watching)
         else watched_off).append(row)
    if watched_off:
        await asyncio.to_thread(resident.note_withheld, watched_off, now)
    # Half the batch is kept for rows a rule filed. A row is already on the
    # store with a deadline (`triage.STALE_S`), where a live state change
    # is evidence about a moment; filled hot-first, a busy house's hot
    # changes took every slot and the filed rows were shown unjudged an
    # hour later. A tripped safety sensor still goes first.
    # And a filed row that has already waited past `triage.SHOW_AFTER_S`
    # goes first in that reserve, oldest first. Ranked by salience alone,
    # whose recency weight favours the newest row, a row that lost one
    # lottery lost every later one to whatever was filed after it.
    limit = resident.next_batch_limit(RESIDENT_STATE.get("batch_limit"))
    # The usage window nearly spent (#1674): rows a check filed go in the
    # order their check has been confirmed right, and a check never
    # confirmed waits for the next window, one window at most. Safety rows
    # never wait.
    ordered, deferred = await asyncio.to_thread(_pressure_order, ready, now)
    if ordered is not None:
        picked = {"batch": ordered[:limit],
                  "waiting": max(0, len(ordered) - limit) + len(deferred)}
    else:
        picked = signals.batch(ready, limit,
                               filed_reserve=limit // 2,
                               overdue_before=now - triage.SHOW_AFTER_S)
    batch = picked["batch"]
    taken = {id(row) for row in batch}
    RESIDENT_PENDING.clear()
    # What did not fit WAITS, exactly as triage's surplus does: the next
    # look is minutes away, `rank` means nothing loses the same lottery
    # twice, and `waiting` is what makes a queue that stopped draining
    # visible rather than quiet.
    RESIDENT_PENDING.extend(row for row in ready if id(row) not in taken)
    RESIDENT_PENDING.extend(kept_back)
    RESIDENT_INFLIGHT.clear()
    RESIDENT_INFLIGHT.update(int(s["finding_ts"]) for s in batch
                             if s.get("finding_ts"))
    RESIDENT_STATE["waiting"] = picked["waiting"]
    RESIDENT_STATE["queue_len"] = len(RESIDENT_PENDING)
    RESIDENT_STATE["hot_pending"] = sum(
        1 for s in RESIDENT_PENDING if s.get("hot"))
    if not batch:
        RESIDENT_INFLIGHT.clear()
        return {"looked": False, "queue": len(RESIDENT_PENDING),
                "watched": len(watched_off), "surfaced": surfaced}

    notes = []
    for sig in batch:
        note = await asyncio.to_thread(
            resident.watch_note, str(sig.get("subject") or ""))
        if note:
            notes.append(note)
    look_inputs: dict = {}   # what the prompt was built from, for a capture
    # One read of the graded log for both of its uses: the worked examples,
    # and the subjects the household keeps saying mattered after a look
    # passed them over — shown to the look AND floored after its reply.
    graded_items = await asyncio.to_thread(outcomes_area._graded_items, now)
    passed_over = await asyncio.to_thread(outcomes_area._overruled, graded_items)
    # The owner's earlier Wrong answers about these subjects, by id (#2534).
    answer_rows, offered = await asyncio.to_thread(
        resident_cases_area._owner_answers, outcomes.scope_subjects(batch))
    listed = await asyncio.to_thread(
        _open_case_rows, judging=[s.get("finding_ts") for s in batch])
    prompt = resident.first_look_prompt(
        # `numbered=False`: `first_look_prompt` lays the rows out in its own
        # numbered list, and two numbers on one row is a reply that means
        # two different signals depending on which one it counted.
        signals.prompt_rows(batch, now, numbered=False),
        # The load-bearing half. "That contact is on a cupboard nobody
        # opens" is exactly the kind of thing a homeowner has already said
        # once, and a look that cannot read it re-litigates every
        # correction they have ever made. Retrieved for the batch's own
        # subjects, so a look at twelve signals reads the facts about
        # those twelve and not the head of a document about the house.
        await asyncio.to_thread(
            card_runs_area._memory_block, entities=outcomes.scope_subjects(batch),
            query=look_context_area._subject_names(outcomes.scope_subjects(batch))),
        listed,
        now_line=_now_line(now), watch_notes=notes,
        used_by=look_context_area._used_by_rows(outcomes.scope_subjects(batch)),
        controlled_by=look_context_area._controlled_by_rows(outcomes.scope_subjects(batch)),
        examples=await asyncio.to_thread(outcomes_area._outcome_examples, batch, now,
                                         graded_items=graded_items),
        situation_line=await asyncio.to_thread(understanding_area._situation_line, now),
        rule_records=await asyncio.to_thread(understanding_area._rule_records, batch),
        passed_over=outcomes.overruled_lines(batch, passed_over),
        identity=look_context_area._identity_rows(outcomes.scope_subjects(batch)),
        weather_line=look_context_area._weather_line(outcomes.scope_subjects(batch), now),
        owner_answers=answer_rows,
        inputs=look_inputs)
    TRIAGE_STATE["runs"] = _triage_runs_today(now) + 1
    RESIDENT_STATE["last_look_at"] = now
    RESIDENT_STATE["held_since"] = 0.0
    await asyncio.to_thread(status_area._note_first_look, now)
    try:
        # No tools: this is a LOOK, not a search. What it is asked is
        # whether a signal deserves another thought, which is answerable
        # from a sentence — and a cheap tier that could reach for history
        # would stop being the cheap tier.
        model, extra = _model_for(resident.JOB_FIRST_LOOK, tier)
        result = await _claude(
            engine.run_claude, prompt, resident.FIRST_LOOK_SYSTEM, model,
            resident.TIMEOUT_S, resident.MAX_TURNS, "resident",
            job=resident.JOB_FIRST_LOOK, schema=resident.FIRST_LOOK_SCHEMA,
            **extra,
            # A batch holding a hot signal — a leak, smoke, a safety device
            # — takes the seat a press would, ahead of every card refresh.
            priority=(run_queue.SAFETY if any(s.get("hot") for s in batch)
                      else run_queue.SCHEDULED))
    except Exception as exc:  # noqa: BLE001 — the signals are already in
        # hand; what is at stake is only whether anything looked at them.
        log.warning("a first look failed: %s", exc)
        result = {"ok": False, "error": str(exc), "meta": {}}
    run_id = str((result.get("meta") or {}).get("session_id") or "")
    cost = await asyncio.to_thread(_record_usage, result, "resident-look")
    LEDGER.record(resident.JOB_FIRST_LOOK, int(cost.get("total") or 0), now,
                  tier=charge or _ran_tier(result, resident.JOB_FIRST_LOOK),
                  ordinary=all(signals_in_area._ordinary(s, now) for s in batch))

    if not result.get("ok"):
        if journal.classify(result) == "timeout":
            _resident_timed_out(len(batch), RESIDENT_STATE.get("batch_limit"))
        return await _resident_run_failed(batch, run_id, now, surfaced)
    RESIDENT_STATE["left_unreviewed"] = 0
    RESIDENT_STATE["timeouts"] = 0
    RESIDENT_STATE["batch_limit"] = resident.grown_batch_limit(
        RESIDENT_STATE.get("batch_limit"))
    await asyncio.to_thread(outcomes_area._capture_look, settings, run_id, batch,
                            look_inputs, result, cost, now)
    floors = outcomes.overruled_floors(batch, passed_over)
    for i, signal in enumerate(batch, 1):
        # "They said that freezer was fine" is a reason to let a peak go,
        # and not one that has been warm for an hour since. Once it has a
        # card, the look is free again.
        if (i not in floors
                and await signals_in_area._food_past_wrong(signal, now) == "hour"
                and not await asyncio.to_thread(
                    past_answers.live_about,
                    str(signal.get("subject") or ""),
                    findings_store.RESIDENT_SOURCE)):
            floors[i] = ("investigate", "it has been warm for an hour since "
                                        "it was last called fine")
    verdicts = resident.parse_first_look(
        _answer(result), len(batch), batch, floors=floors,
        device_class=_device_class, nothing_listed=not listed)
    # A reason that gives another length than the check measured is not used.
    unused = began.settle_look(batch, verdicts, resident.NOT_ITSELF, now)
    if unused:
        await asyncio.to_thread(decision_trail.note_many, unused, now)
    # The answer a verdict says it rested on is kept, for the look's record,
    # only when it is one the look was handed about that signal's own
    # subject; any other id is dropped, never matched by words.
    for i, signal in enumerate(batch, 1):
        answer = verdicts.get(i)
        if isinstance(answer, dict) and answer.get("relied_on") and \
                offered.get(answer["relied_on"]) != str(
                    signal.get("subject") or ""):
            answer.pop("relied_on", None)
    # Nor one that lets a device go that passed its rule's own test, with
    # nothing said about the device.
    unused = rule_record.settle_look(batch, verdicts,
                                     look_context_area._uses, resident.NOT_ITSELF)
    if unused:
        await asyncio.to_thread(decision_trail.note_many, unused, now)
    # A sensor the household called broken is not reasoned about (#701):
    # whatever the look said of it, it is let go, with a trail entry; the
    # never-ignore floors keep a leak, a lock or an alarm whatever was said.
    verdicts = await asyncio.to_thread(_set_aside_broken, batch, verdicts)
    return await _resident_apply(batch, verdicts, run_id, now, settings,
                                 thinking, surfaced, len(watched_off))


def _set_aside_broken(batch: list[dict], verdicts: dict) -> dict:
    try:
        faulty = corrections.known_faulty()
    except Exception as exc:  # noqa: BLE001 — unread sets nothing aside
        log.debug("could not read the sensors called broken: %s", exc)
        return verdicts
    return resident.set_aside_broken(batch, verdicts, faulty,
                                     device_class=_device_class)


def _resident_timed_out(size: int, limit) -> None:
    """A look stopped at its time limit (#721): nothing in its batch was
    reviewed, and all of it is already going back on the pending list
    (`_resident_run_failed`), so the next look resumes from those rows. Say
    how many, and take a smaller batch next time when this one was nearly
    full — the same batch again is the same timeout again."""
    RESIDENT_STATE["left_unreviewed"] = int(size)
    RESIDENT_STATE["timeouts"] = int(RESIDENT_STATE.get("timeouts") or 0) + 1
    RESIDENT_STATE["batch_limit"] = resident.shrunk_batch_limit(size, limit)
    log.warning("a first look ran out of time with %d row(s) unreviewed; they "
                "stay queued and the next look takes at most %d", size,
                resident.next_batch_limit(RESIDENT_STATE["batch_limit"]))


async def _resident_run_failed(batch: list[dict], run_id: str, now: float,
                               surfaced: int) -> dict:
    """A look that did not come back. Every filed row is shown as it is.

    `triage.RUN_FAILED` rather than a sentence this file wrote, because a
    row a rule filed is in the triage lifecycle whatever judged it and one
    vocabulary is what stops "nothing looked at this" being said two ways
    on two cards. Every signal goes back, the filed rows too: the row is on
    the list now, which is louder than waiting, and the next look can still
    give it the verdict this one could not — a failed run is not a verdict
    about anything, and dropping it is the one thing this loop must not do.
    """
    decided = {int(s["finding_ts"]): ("untriaged", triage.RUN_FAILED)
               for s in batch if s.get("finding_ts")}
    moved = await asyncio.to_thread(
        findings_store.record_triage, decided, run_id, now) if decided else []
    if moved:
        await dispatch_area._announce_findings([f for f in moved if f["status"] != "held"])
    # Every signal goes back, the filed rows included: a failed run is not a
    # verdict, and a row shown under `RUN_FAILED` that nothing offers again
    # says nothing looked at it for the rest of its life. The next look may
    # still give it one (`findings_store.late_verdict_welcome`).
    RESIDENT_PENDING.extend(batch)
    RESIDENT_INFLIGHT.clear()
    RESIDENT_STATE["queue_len"] = len(RESIDENT_PENDING)
    return {"looked": True, "ok": False, "shown": len(moved),
            "surfaced": surfaced + len(moved)}


async def _resident_apply(batch: list[dict], verdicts: dict[int, dict],
                          run_id: str, now: float, settings: dict,
                          thinking: str, surfaced: int, watched: int) -> dict:
    """What the four verdicts do.

    `ignore` takes a filed row off a screen only by SAYING so about that
    row in a reply that parsed — which `parse_first_look` guarantees by
    answering for every index. Every other verdict elevates a filed row,
    because a row somebody may still have to act on is the safe direction.
    A `watch` reason is never printed on a card (#1420): it goes on the
    decision trail, and a filed row given `watch` is still investigated —
    held only when that investigation is parked or comes back empty, unless
    a floor keeps it shown (safety, protected, hot, a forced verdict,
    `not_news_floor`).
    """
    await asyncio.to_thread(outcomes.record_look, batch, verdicts, run_id, now)
    decided: dict[int, tuple[str, str]] = {}
    counts = {word: 0 for word in resident.VERDICTS}
    # `(signal, why, row it refines or 0)`: the look's reason travels with
    # the signal, because the investigation was sent to answer it.
    to_investigate: list[tuple[dict, str, int]] = []
    # Filed rows held back until their investigation answers: {ts: why}.
    looked_into: dict[int, str] = {}
    requeue: list[dict] = []
    filed_cases = 0
    let_go: list[dict] = []
    # Filed rows the look gave `watch` and no floor keeps shown: held if
    # their investigation is parked or comes back empty (#1420).
    watch_rows: set[int] = set()
    # Filed rows from a rule nobody here has ever agreed with (1577): held
    # with their record unless their investigation rewrites them on a
    # measurement. {ts: the row's record}.
    record_gated: dict[int, str] = {}
    # Filed rows whose premise the look says is wrong: {ts: why}.
    disproved: dict[int, str] = {}
    for i, signal in enumerate(batch, 1):
        answer = verdicts.get(i) or {"verdict": "watch",
                                     "why": resident.SKIPPED,
                                     "forced": True, "fallback": True}
        verdict, why = answer["verdict"], answer["why"]
        if answer.get("fault"):
            signal["fault"] = answer["fault"]
        # A not-news word the floor refused (`resident.parse_first_look`'s
        # `not_news`): the row is shown, and the look's reason is its
        # argument for not showing it, so the row's record carries none and
        # the card does not contradict itself (#1409). The investigation
        # is still handed it.
        card_why = "" if answer.get("not_news") else why
        counts[verdict] += 1
        ts = int(signal.get("finding_ts") or 0)
        if verdict == "ignore":
            let_go.extend(replies_area._signal_decisions([signal], "look_ignore", why))
            if ts:
                # A row the look called already answered, marked wrong
                # before or a duplicate is held even if silence already
                # showed it (`findings_store.record_triage`'s third slot).
                # The card it named (`same_as`) keeps the look's sentence
                # about it only when the owner can see that card, and the
                # word decides the store's floor (#790).
                decided[ts] = ("held", why, bool(answer.get("already")),
                               int(answer.get("same_as") or 0),
                               str(answer.get("already") or ""))
            continue
        if (ts and answer.get("fallback") and signal.get("record_hold")
                and not resident.never_ignore(signal)[0]):
            # The reply said nothing about a row from a rule the household
            # marked wrong three times in a row: held, not shown (#698).
            # Never over a floor: a protected, safety or hot signal is
            # shown whatever its rule's record, the gate's own rule
            # (`rule_record.never_held`) read again on the signal, which
            # carries the flags a row does not.
            decided[ts] = ("held", str(signal["record_hold"]))
            continue
        if ts and signal.get("source") == house_book.SOURCE:
            # A house-book question is already on screen as the question it
            # is: anything but `ignore` leaves it there, and nothing about
            # a question for the person is worth an investigation's run.
            continue
        safety = bool(signal.get("safety")) or signals_in_area._is_safety_signal(signal)
        if verdict == "watch" and not answer.get("fallback"):
            # `watch` is the look saying it is not sure yet — "if it happens
            # again", "until somebody next tidies" (#1420). Its reason is
            # the look's triage, not news about the house: it goes on the
            # decision trail (`explain_decision` reads it) and never on a
            # card, so a card is not shown arguing against itself. A filed
            # row is still looked into, as before; only one whose
            # investigation then finds nothing to say is held for it
            # (`_settle_looked_into`'s `hold`).
            card_why = ""
            if ts and not safety:
                # (A safety row's watch is noted below, with the live ones.)
                let_go.extend(replies_area._signal_decisions([signal], "look_watch", why))
                if (not answer.get("forced")
                        and not resident.never_ignore(signal)[0]):
                    watch_rows.add(ts)
        if ts and not safety and not answer.get("fallback") and (
                verdict in ("watch", "investigate")
                or (verdict == "act" and not signal.get("hot"))):
            # A row already filed that the look thinks is worth more than
            # nothing is LOOKED INTO before anybody is asked about it:
            # "it might be something" and "worth going and looking" are
            # both questions brAIn's own tools can usually answer, and a
            # card shown first and refined later is a card the person
            # read in its rule's generic words. It stays `triaging` until
            # the investigation rewrites it, sets it aside, or could not
            # run — `_settle_looked_into` shows it then, exactly as before.
            looked_into[ts] = card_why
            if answer.get("premise") and why:
                disproved[ts] = why
            if (signal.get("record_hold")
                    and await asyncio.to_thread(resident_cases_area._unconfirmed_record, signal)):
                record_gated[ts] = str(signal["record_hold"])
            to_investigate.append((signal, why, ts))
            continue
        if ts:
            decided[ts] = ("elevated", card_why)
        if verdict == "watch":
            if answer.get("fallback"):
                # Nobody said "watch" — the reply skipped this one or could
                # not be read. Persisting a watch from that muted the
                # subject for a fortnight on the strength of nothing; a
                # live signal goes back for the next look instead, and a
                # filed row is already on the list.
                if not ts:
                    requeue.append(signal)
                continue
            await asyncio.to_thread(resident.watch, signal, why, now)
            let_go.extend(replies_area._signal_decisions([signal], "look_watch", why))
            continue
        lane_ts = signals_in_area._safety_case_for(signal) if safety else 0
        if verdict == "act" and signal.get("hot") and safety:
            if lane_ts:
                # The lane filed and sent this trip before any look ran;
                # the look's `act` agrees with it, and what is left worth a
                # run is context ON that card — an investigation that
                # refines the lane's row rather than a second card.
                to_investigate.append((signal, why, lane_ts))
                continue
            # A trip the lane could not see as a trip (already `on` when
            # the panel started): the same case, through the other door.
            if await _file_safety_case(signal, why, run_id, now):
                filed_cases += 1
            continue
        # `investigate`, and every `act` that is not a tripped safety
        # sensor: the honest answer to "something is wrong now" on anything
        # else is to go and find out what, which is the next tier. A filed
        # row is what the investigation REFINES, never what it files beside.
        to_investigate.append((signal, why, ts or lane_ts))
    if requeue:
        RESIDENT_PENDING.extend(requeue)
    if let_go:
        await asyncio.to_thread(decision_trail.note_many, let_go, now)

    moved = await asyncio.to_thread(
        findings_store.record_triage, decided, run_id, now) if decided else []
    # What the look typed as normal for this thing answers the next report
    # like it too, while it stays inside what was seen.
    for i, signal in enumerate(batch, 1):
        normal = (verdicts.get(i) or {}).get("normal")
        ts = int(signal.get("finding_ts") or 0)
        if normal is not None and (decided.get(ts) or ("",))[0] == "held":
            await asyncio.to_thread(settled_normal.remember, ts, normal, now)
    shown = [f for f in moved if f["status"] != "held"]
    if shown:
        await dispatch_area._announce_findings(shown)
    RESIDENT_INFLIGHT.clear()

    # Only a row nobody has been shown yet can be held back: one already on
    # the list keeps its place, and its investigation refines it in place.
    if looked_into:
        before = await asyncio.to_thread(findings_store.statuses, list(looked_into))
        late = {t: ("elevated", looked_into[t]) for t in looked_into
                if before.get(t) == "open"}
        for ts in [t for t in looked_into if before.get(t) != "triaging"]:
            looked_into.pop(ts)
        # A row silence already showed takes the look's reason in place of
        # "nothing looked at this", and its investigation refines it in
        # place (`record_triage` touches only a row nothing ever judged).
        if late:
            await asyncio.to_thread(findings_store.record_triage, late,
                                    run_id, now)
    # Judged, and waiting for an investigation rather than for a look.
    RESIDENT_LOOKED_INTO.update(looked_into)
    try:
        investigated = await resident_cases_area._resident_investigations(
            to_investigate, now, settings, thinking)
        await asyncio.to_thread(_hold_disproved, disproved, run_id, now)
        # Before the rewritten rows are shown: one that is a side effect of
        # its device's own fault is told as that fault, once.
        await _file_device_faults(now)
        # A rewrite that was refused for its length found something, and only
        # its words are not used: the row is shown in its rule's own.
        for signal, _why, ts in to_investigate:
            if signal.pop("draft_refused", None):
                watch_rows.discard(ts)
        settled = await _settle_looked_into(looked_into, run_id, now,
                                            hold=watch_rows,
                                            by_record=record_gated)
    finally:
        RESIDENT_LOOKED_INTO.difference_update(looked_into)
    await _file_device_faults(now)
    held_first = len(moved) - len(shown)
    shown = shown + settled["shown"]
    log.info("first look: %d signal(s) — %d ignored, %d watched, %d to "
             "investigate, %d acted on; %d finding(s) shown, %d held",
             len(batch), counts["ignore"], counts["watch"],
             counts["investigate"], counts["act"], len(shown),
             held_first + settled["held"])
    return {"looked": True, "ok": True, "batch": len(batch),
            "verdicts": counts, "shown": len(shown),
            "held": held_first + settled["held"], "watched": watched,
            "resolved": settled["held"],
            "cases": filed_cases + investigated["filed"],
            "investigated": investigated["ran"],
            "surfaced": surfaced + len(shown)}


def _hold_disproved(disproved: dict[int, str], run_id: str,
                    now: float) -> None:
    """Set aside, with the look's own sentence, each row whose premise the
    look disproved and whose investigation did not rewrite it (parked, failed
    or empty): shown, it was the rule's advice beside brAIn's word that the
    advice is wrong. A serious row, or one about safety, a door, food or water
    (`same_look.floor`), stays shown, and so does one a person touched."""
    left = {}
    for ts, why in disproved.items():
        row = findings_store.get(ts) or {}
        judged = str((row.get("triage") or {}).get("run_id") or "")
        if not same_look.floor(row) and (row.get("status") == "triaging" or (
                row.get("status") == "open" and judged == run_id)):
            left[ts] = ("held", why, True)
    if left:
        findings_store.record_triage(left, run_id, now)
        wrong_premise.strip_held(left)


async def _file_device_faults(now: float) -> int:
    """Give a device's own fault its card when the row that carried it was
    set aside, or was about a side effect of it (`device_fault`). Never
    raises: the rows have been dealt with already."""
    def file() -> list[dict]:
        rows = findings_store.list_all()
        settled = look_context_area._settled_devices()[0]
        devices, device_of = look_context_area._DEVICES, look_context_area._DEVICE_OF
        live, filed = findings_store.LIVE_STATES, []
        for row, cause in device_fault.owed(rows, device_of, devices, live,
                                            now, settled):
            case = device_fault.case_for(
                row, cause,
                str(devices[device_of[cause]].get("name") or "")
                or str((_NAMES.get(row["entity_id"]) or {}).get("name")
                       or row["entity_id"]),
                str((_NAMES.get(cause) or {}).get("name") or cause), live)
            case["fix"] = card_ends.with_ending(case["fix"], [],
                                                [case["clears_when"]])
            card = findings_store.add_case(case, when=now)
            if card is None:
                continue        # said already, or answered
            filed.append(card)
            if row.get("status") == "open":
                device_fault.put_behind(row["ts"], card["ts"])
        return filed
    try:
        filed = await asyncio.to_thread(file)
        if filed:
            log.info("%d device(s) report a fault only a row set aside spoke "
                     "of; filed", len(filed))
            await dispatch_area._announce_findings(filed)
        return len(filed)
    except Exception as exc:  # noqa: BLE001 - see above
        log.warning("could not file a device's own fault: %s", exc)
        return 0


# Why a row the first look said can wait was held after its investigation
# (`_settle_looked_into`'s `hold`), said as what brAIn did, never as the
# look's argument (#1420, #1860).
HELD_NOTHING_FOUND = ("brAIn judged this could wait, and looking closer "
                      "found nothing that needs you yet.")
HELD_PARKED = ("brAIn judged this could wait, and had no closer look to "
               "spare for it.")


async def _settle_looked_into(looked_into: dict[int, str], run_id: str,
                              now: float, *,
                              hold: set[int] | None = None,
                              by_record: dict[int, str] | None = None) -> dict:
    """Show what an investigation was sent to answer, once it has answered.

    Three endings, read off the store rather than off the investigation's
    return value, because the row is the truth and an investigation that
    raised still left it somewhere:

      * **rewritten** (`refine` moved it to `open`) — shown and announced
        now, in the words of the run that looked;
      * **set aside** (`hold_after_look`: the run said it is not worth
        anybody's attention) — stays `held` with its reason, announced to
        nobody, still in History where the homeowner can put it back. This
        is the self-resolution: brAIn found the answer and nobody had to be
        asked;
      * **still `triaging`** — the run failed, made no claim, reached a
        duplicate, or was PARKED because there was none to spare for it
        (`Ledger.investigations_left`, or the day's allowance). The row is
        shown with the first look's reason, exactly what happened before
        this existed, and a parked investigation still refines it later
        (`REFINABLE` includes `open`). An allowance that is spent is a
        reason to wait, never a reason to hide a row.

    Returns ``{shown, held}`` — the rows shown, and how many were resolved
    without asking.
    """
    if not looked_into:
        return {"shown": [], "held": 0}
    statuses = await asyncio.to_thread(findings_store.statuses,
                                       list(looked_into))
    # A row the look said can wait (`watch`, `hold`) whose investigation
    # wrote nothing is held, with no reason on it — the look's sentence is
    # on the decision trail — rather than shown arguing against itself
    # (#1420). The store's not-news slot keeps a lock, an alarm, a leak or
    # smoke sensor, a security check or a critical row shown (`record_triage`).
    # A row from a rule nobody here has agreed with whose investigation
    # wrote nothing is held with that record, as silence holds it (1577):
    # the look keeping it was no fresh evidence (`rule_record.unconfirmed`).
    # Every held row carries one line saying why (#1860): the look's
    # sentence stays on the trail, and the row says only what brAIn did.
    parked = {int(t or 0) for _, _, t in RESIDENT_PARKED}
    waiting = {ts: (("held", (by_record or {})[ts]) if ts in (by_record or {})
                    else ("held", HELD_PARKED if ts in parked
                          else HELD_NOTHING_FOUND, True)
                    if ts in (hold or ()) else ("elevated", why))
               for ts, why in looked_into.items()
               if statuses.get(ts) == "triaging"}
    moved = await asyncio.to_thread(
        findings_store.record_triage, waiting, run_id, now) if waiting else []
    refined = []
    for ts, status in statuses.items():
        if status == "open" and ts not in waiting:
            row = await asyncio.to_thread(findings_store.get, ts)
            if row:
                refined.append(row)
    shown = [f for f in moved if f["status"] != "held"] + refined
    if shown:
        await dispatch_area._announce_findings(shown)
    held = (sum(1 for s in statuses.values() if s == "held")
            + sum(1 for f in moved if f["status"] == "held"))
    RESIDENT_STATE["resolved"] = RESIDENT_STATE.get("resolved", 0) + held
    if held:
        log.info("the Resident looked into %d finding(s) and set them aside "
                 "without asking", held)
    return {"shown": shown, "held": held}


# What a case filed straight off a hot safety signal says it wants done.
# `consent: False` because the action IS the notification and brAIn has
# already sent it — an action row that asked permission to do what it has
# done is a button that means nothing. Nothing else on this path has a
# shape: a leak is not a thing software may turn a valve off about without
# being asked, which is `playbooks.py`'s own first rule.
SAFETY_ACTION = {"label": "Tell me now", "shape": "notify", "consent": False,
                 "detail": "brAIn sent this the moment the sensor tripped, "
                           "whatever the hour."}


async def _file_safety_case(signal: dict, why: str, run_id: str,
                            now: float) -> bool:
    """A tripped safety sensor the LOOK reached first, as a case, announced.

    The lane (`_safety_trip`) normally got there before any look ran, and
    then this files nothing: one trip is one card, and the look's verdict
    is already what the lane did. It still exists for the trip the lane
    could not see as a trip — a sensor that was already `on` when the
    panel started, so the bus never saw it change — and it files the same
    shape under the same source, so the notifier, the mute refusal and the
    feed cannot tell which door it came through.
    """
    trip = signals_in_area.SAFETY_TRIPS.get(str(signal.get("subject") or "")) or {}
    # The lane's card for this trip, still there or already answered: a
    # person who has dealt with it is not sent the same news again.
    if signals_in_area._safety_case_for(signal) or (trip.get("ts") and float(
            signal.get("seen_at") or now) - float(trip.get("at") or 0)
            < signals_in_area.SAFETY_DEBOUNCE_S):
        RESIDENT_STATE["duplicates"] += 1
        return False
    local = _local_now(now)
    base = str(signal.get("text") or signal.get("subject") or "").strip()
    text = (f"{base} ({local:%a} {local.day} {local:%b}, "
            f"{numfmt.house_clock(local.hour, local.minute)})")[:findings_store.MAX_TEXT]
    row = {
        "text": text,
        "claim": text,
        "detail": why,
        "kind": "problem",
        # `critical` and `high` together are what `notify_router.tier_of`
        # reads as *escalate*: pushed through quiet hours and repeated on a
        # ladder, which is the one delivery a leak at three in the morning
        # is owed.
        "severity": "critical",
        "stakes": "high",
        "confidence": 1.0,
        "entity_id": signal.get("subject") or "",
        "fixable": False,
        "source": SAFETY_SOURCE,
        "source_title": "Safety sensors",
        "evidence": _case_evidence(signal),
        "actions": [dict(SAFETY_ACTION)],
        "fix": signals_in_area.SAFETY_FIX,
    }
    filed = await asyncio.to_thread(
        findings_store.add_case, row, run_id=run_id, when=now)
    if filed is None:
        RESIDENT_STATE["duplicates"] += 1
        return False
    subject = str(signal.get("subject") or "")
    if subject:
        signals_in_area.SAFETY_TRIPS[subject] = {"at": now, "ts": int(filed["ts"])}
    await signals_in_area._tell_now(filed)
    log.warning("the Resident filed a safety case: %s", filed["text"])
    return True


def _case_evidence(signal: dict) -> list[dict]:
    """The signal's own observations, in the shape a case stores them.

    `when` is a string on a case and a float on a signal, so it is rendered
    here rather than left for `_clean_evidence` to stringify an epoch into
    a number nobody can read.
    """
    out = []
    for row in (signal.get("evidence") or [])[:findings_store.MAX_EVIDENCE]:
        if not isinstance(row, dict):
            continue
        when = float(row.get("when") or signal.get("seen_at") or 0.0)
        out.append({
            "entity": str(row.get("entity") or ""),
            "value": str(row.get("value") or ""),
            "when": time.strftime("%Y-%m-%d %H:%M",
                                  time.localtime(when)) if when else "",
        })
    return out
