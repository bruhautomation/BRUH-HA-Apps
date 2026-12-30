"""Signals on their way to the Resident: safety subjects, closures, what is settled."""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time

import actions
import answers as answers_mod
import baselines
import budget_lane
import checks
import corrections
import decision_trail
import deliveries
import eventbus
import findings_store
import knowledge_store
import look_limits
import notify_router
import numfmt
import outcomes
import override_ledger
import past_answers
import resident
import shadow
import signals
import textclip
import triage
import unusual_mute
from checks._util import House

import areas.dispatch as dispatch_area
import areas.jobs as jobs_area
import areas.look_context as look_context_area
import areas.notify as notify_area
import areas.outcomes as outcomes_area
import areas.replies as replies_area
import areas.resident_cases as resident_cases_area
import areas.resident_look as resident_look_area
import areas.stop_watching as stop_watching_area
import areas.todo as todo_area
import areas.understanding as understanding_area
from areas.common import (
    _NAMES, _clock_at, _device_class, _findings_notify_target, _local_now,
    _notify_route, _read_shared_memory,
)
from areas.options import log_safe
from areas.jobs import (
    CHECKS_STATE, CLOSURE_SUBJECTS, CLOSURE_SUBJECT_TTL_S,
    MAX_CLOSURE_SUBJECTS, MAX_SAFETY_SUBJECTS, RESIDENT_INFLIGHT,
    RESIDENT_PENDING, RESIDENT_STATE, SAFETY_SOURCE, SAFETY_SUBJECTS, SAFETY_SUBJECT_TTL_S,
)

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# The Resident — signals in, one cheap look, a case
# ---------------------------------------------------------------------------
#
# Three rules, and every function below is written against them.
#
# **Nothing here changes a house.** The strongest thing a verdict can buy is
# a CASE — a claim in front of a person with the endings on it — and `act`
# means file one and say so on a phone. Today's plan → consent → apply path
# stays the only route from a model to somebody's `/config`, which is the
# hardening this add-on's trustworthiness rests on and which a loop that
# could call a service unattended would throw away in one release.
#
# **A gate holds the batch; it never drops it.** No credential, the
# automatic switch off, the usage window spent: each means no run is
# spawned and the signals WAIT, bounded by `RESIDENT_QUEUE_MAX`. What keeps
# that honest for a row a rule filed is `triage.STALE_S` — a finding left
# waiting past the hour surfaces carrying the sentence that says nothing
# looked at it. Waiting is only silence if nothing comes back.
#
# **Silence surfaces.** `resident.parse_first_look` answers for every index
# whatever came back, and a `check` signal only ever leaves `triaging` for
# `held` when a reply that parsed said `ignore` about that row. A skipped
# row, an unreadable reply and a run that failed all end with the finding
# on the list carrying the reason.


def _note_settled(signal: dict) -> None:
    """Count and log an event no look is asked about."""
    kind = signal["kind"]
    counts = RESIDENT_STATE["settled"]
    counts[kind] = counts.get(kind, 0) + 1
    log.info("noted, with nothing in it to look at (%s): %s", kind,
             log_safe(signal["text"]))


def _resident_offer(signal: dict | None) -> bool:
    """Hand one signal to the Resident. Never blocks and never raises.

    Called from inside the event bus's socket pump, where anything that
    waits stops the read — so the producer side is one `put_nowait` onto an
    unbounded queue and nothing else. The cap, the dedupe and the ranking
    are the tick's, because all three need the whole set in one place and
    none of them may run per event on the loop that also drives the chat
    stream and the terminal proxy. An event with nothing in it to judge
    (`signals.SETTLED_KINDS`) is written down here and goes no further.
    """
    if not isinstance(signal, dict) or signal.get("kind") not in signals.KINDS:
        return False
    if signal["kind"] in signals.SETTLED_KINDS:
        _note_settled(signal)
        return False
    try:
        jobs_area.RESIDENT_QUEUE.put_nowait(signal)
    except asyncio.QueueFull:  # pragma: no cover — the queue is unbounded
        return False
    return True


def _resident_offer_many(rows, adapter, *args) -> int:
    """`adapter` over each row, onto the queue. Returns how many landed.

    Every adapter answers None for a row it has nothing to say about, which
    is the whole filter — so the count is what was offered rather than what
    was handed in, and the difference is the adapter doing its job. A row
    that makes an adapter raise is logged and skipped: a producer's bad row
    must not take down the pass that found it, which is `journal.record`'s
    rule one loop over.
    """
    offered = 0
    for row in rows or []:
        try:
            signal = adapter(row, *args)
        except Exception as exc:  # noqa: BLE001 — see the docstring
            log.debug("could not build a signal from a row: %s", exc)
            continue
        if _resident_offer(signal):
            offered += 1
    return offered


# Which adapter a findings row goes through, by the producer that filed it.
#
# A row is a row, and `from_finding` takes any of them — but the three
# measurement stores have adapters of their own and the difference is the
# WEIGHT, which is the kind: a room that will be at freezing by morning
# outranks a tidy-up (`thermal` 0.24 against `check` 0.20) and a dishwasher
# waiting to be emptied is below both (`appliance` 0.10), which is the same
# judgement `notify_router` already makes about the same producers. Reading
# them all as `check` would flatten that and leave the ordering to severity
# alone, which is the axis this table exists to be separate from.
_FINDING_ADAPTERS = (
    ("check:climate.", signals.from_thermal),
    ("check:chore.", signals.from_appliance),
    ("check:base.", signals.from_baseline),
)


def _signal_for_finding(row: dict, now: float,
                        ctx: signals.RegistryContext) -> dict | None:
    """One findings row as a signal, through whichever adapter fits it."""
    source = str(row.get("source") or "")
    signal = None
    for prefix, adapter in _FINDING_ADAPTERS:
        if source.startswith(prefix):
            signal = adapter(row, now, ctx)
            break
    else:
        signal = signals.from_finding(row, now, ctx)
    if isinstance(signal, dict):
        # When it began and that it passed its rule's own test, as the check
        # measured them (`same_look.measured`), beside the published keys.
        signal.update({k: row[k] for k in ("began", "passed_record")
                       if row.get(k)})
    return _with_reply(signal, row)


# How much of what the person typed under a card rides into the look: an
# evidence value's own cap, less the two quote marks.
REPLY_EVIDENCE_CHARS = signals.MAX_EVIDENCE_VALUE - 2


def _with_reply(signal: dict | None, row: dict) -> dict | None:
    """The person's newest reply on the row, first among the evidence.

    A card still waiting for its look carries a Respond line, and what is
    typed there lands on the row's thread — which nothing handed the look,
    so "it is propped open on purpose" was said to a card and then judged
    by a run that never heard it. It goes first, ahead of the detail,
    because the row's cap keeps the first rows and a reply is the one
    piece of evidence nothing else could have supplied.
    """
    if not isinstance(signal, dict):
        return signal
    said = [t for t in (row.get("thread") or [])
            if isinstance(t, dict) and t.get("who") == "you"
            and str(t.get("text") or "").strip()]
    if not said:
        return signal
    words = textclip.clip(" ".join(str(said[-1]["text"]).split()),
                          REPLY_EVIDENCE_CHARS)
    reply = signals.evidence_row("the homeowner replied", f"“{words}”",
                                 float(said[-1].get("at") or 0))
    return {**signal, "evidence": [reply, *(signal.get("evidence") or [])]}


def _pending_finding_ts() -> set[int]:
    """The findings already waiting for a look, by row id.

    Two producers offer a check row — the pass that filed it and the sweep
    of `awaiting_triage()` on every tick — so the same finding arrives
    twice by construction. It is deduped on the ROW rather than by
    `signals.dedupe`, which folds by `(kind, subject)` and would take two
    different rules' rows about one sensor for one signal, leaving the
    other to the stale sweep an hour later: a row nobody is shown is the
    one outcome this loop must not produce.
    """
    return {int(s["finding_ts"]) for s in RESIDENT_PENDING
            if s.get("finding_ts")} | set(RESIDENT_INFLIGHT)


def _offer_findings(rows: list[dict], now: float) -> int:
    """Rows a producer filed, as signals — each offered exactly once.

    `finding_ts` is carried BESIDE the published signal keys rather than on
    them: `signals.SIGNAL_KEYS` is a closed set on purpose, and a check
    signal's subject is an entity id or a check id (`from_finding` says so),
    so the row's own id has nowhere else to ride. It is what
    `record_triage` keys the verdict on, and reading it back out of a
    subject string would be a second answer to "which row is this".
    """
    have = _pending_finding_ts()
    ctx = look_context_area._signal_context()
    offered = 0
    for row in rows or []:
        ts = int(row.get("ts") or 0)
        if not ts or ts in have:
            continue
        try:
            signal = _signal_for_finding(row, now, ctx)
        except Exception as exc:  # noqa: BLE001 — `_resident_offer_many`'s rule
            log.debug("could not build a signal from finding %s: %s", ts, exc)
            continue
        if signal is None:
            continue
        # When the row started waiting rides beside its id, for the same
        # reason: the batch serves the rows past `triage.SHOW_AFTER_S`
        # oldest-first, and the signal's own `seen_at` is when it was
        # OFFERED (every sweep re-offers), which says nothing about that.
        if row.get("record_hold"):
            # The rule's record rides with the row's id: a look that
            # answers nothing for it holds it (`_resident_apply`).
            signal = {**signal, "record_hold": str(row["record_hold"])}
        RESIDENT_PENDING.append({**signal, "finding_ts": ts,
                                 "waiting_since":
                                     findings_store.waiting_since(row)})
        have.add(ts)
        offered += 1
    return offered


async def _offer_overrides(snapshot: dict, now: float) -> int:
    """The moments somebody put back what a rule did, each handed over once.

    A pass reads a day of the logbook every few hours, so the same event is
    in every pass of that day (`override_ledger.unhanded`). One the queue
    did not take is offered again by the next. One press over several things
    is one signal (`actions.occasions`), except that whatever a look never
    waits for (`_pressing`: a lock, a door, a protected thing) keeps its
    own: what is asked about a signal is asked about the thing it leads with."""
    rows = await asyncio.to_thread(
        override_ledger.unhanded,
        (snapshot.get("actions") or {}).get("overrides") or [])
    ctx, (tz, _name) = look_context_area._signal_context(), baselines.house_timezone()
    taken, offered = [], 0
    for undo in actions.occasions(rows):
        alone = [row for row in undo
                 if (one := signals.from_override(row, now, ctx, tz))
                 and _pressing(one, now)]
        rest = [row for row in undo if row not in alone]
        for part in [[row] for row in alone] + ([rest] if rest else []):
            if _resident_offer_many([actions.as_one(part)],
                                    signals.from_override, now, ctx, tz):
                taken += part
                offered += 1
    await asyncio.to_thread(override_ledger.note_handed, taken, now)
    return offered


# How far outside its own measured band a reading has to be before it is
# worth a LINE IN A BATCH, which is a much lower bar than being worth a
# card: `checks/baseline.unusual` needs six spreads (nine off the whole
# history) and files a finding, and everything under that is dropped by a
# floor nobody can argue with. Those are exactly the readings the first
# look exists to judge — "three spreads on the freezer" is a sentence a
# model can weigh against what the house has said about that freezer, and
# a threshold cannot.
MEASURED_SPREADS = resident.USUAL_SPREADS
# …and how many of them one pass may offer. Past a handful the measurement
# has stopped describing the house (a heating season starting, a meter
# replaced), which is `base.unusual`'s own `MAX_ROWS` argument one floor
# down: fifty signals about a shifted baseline is a batch spent on the
# measurement rather than on the home.
MAX_MEASURED_SIGNALS = 6


def _measurement_signals(snapshot: dict, now: float) -> int:
    """Readings outside their band that no rule filed anything about.

    **Never a fetch.** Everything here is arithmetic over the baseline
    store and the states the checks pass has already collected, which is
    what makes it free — a measurement pass that went and asked the
    recorder would be minutes of work inside the attention loop, which is
    the thing this whole design exists to stop doing.

    The thermal and appliance stores have no sub-threshold answer to offer
    the same way: what `climate.window` and `chore.waiting` read is a live
    five-minute series the pass fetched *for those checks*, and a second
    reading of it here would be a second floor over the same numbers. Their
    rows reach the look as the findings they already are, through
    `_FINDING_ADAPTERS`, weighted as the measurements they are.
    """
    store = snapshot.get("baselines") or {}
    entities = store.get("entities") or {}
    states = snapshot.get("states") or {}
    if not entities or not states:
        return 0
    try:
        tz, _name = baselines.house_timezone()
        bucket = baselines.hour_of_week(now, tz)
    except Exception as exc:  # noqa: BLE001 — a signal is optional
        log.debug("could not bucket the baselines: %s", exc)
        return 0
    ctx = look_context_area._signal_context()
    # The same filters `base.unusual` asks before it files, over the same
    # snapshot: a reading the check would never report (one somebody said
    # is normal here, a phone's pressure, a heater's resistance) is not
    # news for the look either, and handing it over brought it back by
    # another door. `withheld_by` rather than `should_report`, because this
    # writes nothing to the pass's decision trail.
    house = House(snapshot)
    muted, put_off = unusual_mute.rule_muted(), unusual_mute.put_off(now)
    quiet: list[dict] = []
    hits: list[tuple[float, dict]] = []
    for eid, baseline in entities.items():
        st = states.get(eid) or {}
        try:
            value = float(st.get("state"))
        except (TypeError, ValueError):
            continue
        if not checks.baseline.eligible(house, eid, st):
            continue
        rule = house.withheld_by(eid, "base.unusual")
        # A sensor the household called broken, or one of brAIn's own, is
        # no line in a batch (#1935) — unless it crossed the freezing limit,
        # which `base.unusual` raises whatever was said.
        if ctx.is_set_aside(eid) and not checks.baseline.crosses_safety_limit(
                st, baseline):
            continue
        # Compared in the unit its band was measured in (#2236): a probe
        # that reports °F against a band learnt in °C read -4 against -20
        # and offered a cold freezer to the look as a warm one.
        # In the unit the owner said it reports in, where they did (#2239).
        label = str((st.get("attributes") or {})
                    .get("unit_of_measurement") or "")
        own = stop_watching_area._owner_unit(eid, label)
        baseline = stop_watching_area._owner_baseline(eid, baseline, label)
        unit = baseline.get("unit") or ""
        found = baselines.deviation(
            checks._util.in_unit_of(value, own, unit), baseline, bucket)
        if not found or abs(found["sigmas"]) < MEASURED_SPREADS:
            continue
        # Said as the sensor reads it, with the house's figure beside it.
        reads = (numfmt.as_read(value, own) if numfmt.temperature_unit(own)
                 else numfmt.quantity(found["value"], unit))
        text = (f"{house.label(eid)} is reading {reads}, "
                f"{numfmt.number(abs(found['sigmas']))} spreads from "
                f"its usual {numfmt.quantity(found['median'], unit)}")
        if rule is not None:
            quiet.append({"kind": "exception", "subject": eid,
                          "check": unusual_mute.CHECK, "text": text,
                          "reason": unusual_mute.answer_said(rule)})
            continue
        if (muted or eid in put_off) and not _pressing(
                {"kind": "baseline", "subject": eid}, now):
            quiet.append({"kind": "mute", "subject": eid,
                          "check": unusual_mute.CHECK, "text": text,
                          "reason": unusual_mute.RULE_SAID if muted else
                          unusual_mute.card_said(put_off[eid])})
            continue
        hits.append((abs(found["sigmas"]), {
            "entity_id": eid,
            "text": text,
            "value": found["value"],
            "unit": unit,
            "deviation": round(found["sigmas"], 2),
            "source": f"baseline:{found['source']}",
            "ts": now,
        }))
    if quiet:
        decision_trail.note_many(quiet, now)
    if len(hits) > MAX_MEASURED_SIGNALS:
        # As `base.unusual` counts them (`House.within_cap`): one the list
        # already holds, or that was answered, is no part of a flood.
        hits = [h for h in hits if not house.standing("base.unusual", {
            "entity_id": h[1]["entity_id"],
            "text": checks.baseline.unusual_text(house, h[1]["entity_id"])})]
    if not hits or len(hits) > MAX_MEASURED_SIGNALS:
        return 0
    hits.sort(key=lambda h: -h[0])
    return _resident_offer_many([row for _s, row in hits],
                                signals.from_baseline, now, ctx)


def _settled_moves(live: list[dict], now: float,
                   controlled: dict[str, str] | None = None
                   ) -> tuple[list[dict], dict[str, int]]:
    """``(kept, {trail kind: how many held})``: the live readings a look
    still has to judge, and what was let go without one (#2043).

    A state change or a measured signal on an entity with a band is held
    back (`resident.settled_move`) while it is inside its usual range (or
    nearer its usual than a move a person would notice,
    `checks.baseline.min_move`, however tight the band), while a house rule
    stands `base.unusual` or the Resident down for it (the same filter
    `_measurement_signals` asks, and the rule a Wrong on a look's case
    writes), or while it is no further out than moves earlier looks let go
    twice, give or take a noticeable move, or while an automation is
    holding it near its limit (``controlled``: `_controlled_holds`' answer
    for these signals). A band its own drift has moved calls nothing usual:
    the rule and the let-go looks still settle it, so a drift is looked at
    once for each noticeable step. Never
    the safety lane (`budget_lane.on_safety_lane`: a lock, an alarm, a
    door, a leak, smoke or CO), water or security (`budget_lane.kind_of`;
    a soil-moisture figure is not water getting out,
    `budget_lane.water_content`), food storage past its alarm line or
    climbing (#2407), a tripped safety sensor, carbon monoxide, smoke or a
    leaking gas above its usual (`_bad_air`), a reading past the freezing
    limit, food storage whose usual has drifted warmer by
    `resident.USUAL_DRIFT_SPREADS`, or a subject the household keeps saying
    a look passed over wrongly (`outcomes.overruled`). What cannot
    be read holds nothing: the reading goes to the look as before. Every
    kept reading carries `sigmas`, for the look's verdict row.
    """
    try:
        store = baselines.load()
        entities = store.get("entities") or {}
        if baselines.is_stale(store, now):
            entities = {}
        tz, _name = baselines.house_timezone()
        bucket = baselines.hour_of_week(now, tz)
    except Exception as exc:  # noqa: BLE001 — an unread band holds no
        # reading back; a change that is not a number is still read
        log.debug("could not read the baselines for the look: %s", exc)
        entities, bucket = {}, 0
    lazy: dict = {}

    def once(key, read, empty):
        if key not in lazy:
            try:
                lazy[key] = read()
            except Exception as exc:  # noqa: BLE001
                log.debug("could not read %s for the look: %s", key, exc)
                lazy[key] = empty
        return lazy[key]

    kept: list[dict] = []
    held: dict[str, list[dict]] = {}
    for sig in live:
        why = ""
        eid = str(sig.get("subject") or "")
        sig.pop("usual", None)
        sig.pop("let_go", None)
        if _is_safety_signal(sig) or budget_lane.on_safety_lane(
                eid, _device_class(eid)):
            kept.append(sig)
            continue
        baseline = entities.get(eid)
        value = _reading_now(eid)
        if (sig.get("kind") in ("state", "baseline") and value is not None
                and isinstance(baseline, dict)):
            # In the unit its band was measured in (#2236).
            baseline, in_band = _band_units(eid, baseline)
            value = in_band(value)
            why = _settled_why(sig, eid, value, baseline, bucket, now, once,
                               eid in (controlled or {}))
        elif (sig.get("kind") in ("state", "baseline") and value is not None
                and eid in (controlled or {})):
            why = "controlled"      # a sensor nothing has measured yet
        if why:
            held.setdefault(why, []).append(sig)
        else:
            kept.append(sig)
    for kind, rows in held.items():
        decision_trail.note_many([
            row for sig in rows for row in replies_area._signal_decisions(
                [sig], kind, (controlled or {}).get(str(sig.get("subject")))
                if kind == "controlled" else
                sig.get("let_go") or decision_trail.KINDS[kind])], now)
    return kept, {kind: len(rows) for kind, rows in held.items()}


# What each food fridge or freezer read as its changes reached a look's
# gate, newest last (`resident.sustained_climb`). In memory: a restart
# starts it again, which can only delay calling a climb by `CLIMB_S`, and
# the alarm line does not wait for it.
_COLD_SEEN: dict[str, list[tuple[float, float]]] = {}
COLD_SEEN_MAX = 40


def _settled_why(sig: dict, eid: str, value: float, baseline: dict,
                 bucket: int, now: float, once,
                 controlled: bool = False) -> str:
    """`_settled_moves` for one reading: the trail kind, or ""."""
    klass = _device_class(eid)
    kind = budget_lane.kind_of(eid, klass, baseline)
    unit = str(baseline.get("unit") or "")
    trend = baseline.get("trend") or {}
    drift = (float(trend.get("spreads") or 0.0)
             if trend.get("consistent") else 0.0)
    # A band its own drift has moved calls no reading usual, and food
    # storage warming by any amount is a drift. The household's rule and the
    # looks that let the same move go are still asked.
    drifting = not controlled and (
        abs(drift) >= resident.USUAL_DRIFT_SPREADS
        or (kind == budget_lane.COLD and drift > 0))
    if kind == budget_lane.COLD:
        # A food fridge or freezer's compressor swing is settled like any
        # other reading's (#2407), only while it is under its alarm line
        # and not climbing: past the line, or rising for `CLIMB_S` without
        # once falling, it is looked at at once. One an automation holds
        # past that line is held by the automation's own limit instead,
        # with what `_controlled_hold` asks of it, and never while climbing.
        seen = _COLD_SEEN.setdefault(eid, [])
        seen.append((now, value))
        del seen[:-COLD_SEEN_MAX]
        climbing = resident.sustained_climb(
            seen, now, checks.baseline.min_move(unit))
        controlled = controlled and not climbing
        if climbing or (not controlled
                        and budget_lane.past_food_line(value, baseline)):
            return ""
        if not controlled and drift >= resident.USUAL_DRIFT_SPREADS:
            return ""
    elif kind and not budget_lane.water_content(eid, klass):
        return ""
    if numfmt.temperature_unit(unit) and checks.baseline.crosses_safety_limit(
            {"state": value, "attributes": {
                "device_class": "temperature",
                "unit_of_measurement": unit}}, baseline):
        return ""
    found = baselines.deviation(value, baseline, bucket)
    sigmas = found["sigmas"] if found else None
    if sigmas is not None:
        sig["sigmas"] = sigmas
    if _bad_air(eid, value, baseline, now) or (
            drifting and _dangerous_temperature(
                eid, _reading_now(eid), _bands(now).get(eid))):
        return ""
    if eid in once("overruled",
                   lambda: outcomes_area._overruled(outcomes_area._graded_items(now)), {}):
        return ""
    if controlled:
        return "controlled"
    # Outdoor soil getting wetter after rain is the rain (#2411), the
    # reason `base.unusual` gives it too.
    if (found and found["value"] > found["median"]
            and eid in resident_look_area._SOIL_SENSORS and not sig.get("finding_ts")
            and not resident.never_ignore(sig)[0]
            and resident_look_area._soil_after_rain(now).get(eid)):
        return "explained"
    noted = _settled_rule(eid, now, once, "base.unusual",
                          _signal_faults(sig))
    # The smallest move a person would notice, in this reading's unit: a
    # reading nearer its usual than that is inside its range however tight
    # the band, and a move that much past one earlier looks let go is the
    # same move.
    floor = checks.baseline.min_move(unit)
    small = bool(found) and abs(found["value"] - found["median"]) < floor
    slack = floor / found["spread"] if found and found["spread"] else 0.0
    dismissed = ()
    if sigmas is not None and (drifting
                               or abs(sigmas) >= resident.USUAL_SPREADS):
        dismissed = outcomes.dismissed_moves(
            once("verdicts", outcomes.load_rows, []), eid,
            now - resident.WATCH_TTL_S)
    why = resident.settled_move(sig, sigmas, noted=noted, dismissed=dismissed,
                                slack=slack, small=small, drifting=drifting)
    if why == "usual":
        sig["let_go"] = _usual_said(found, unit, floor)
    elif not sig.get("finding_ts") and not resident.never_ignore(sig)[0]:
        kind, said = once(("mute", eid), lambda: unusual_mute.why(eid, now),
                          ("", ""))
        if kind and not _pressing(sig, now):
            why, sig["let_go"] = kind, said
    if not why and found and not drifting and _ordinary(sig, now):
        # What `_outside_long_enough` reads its history against, in the
        # sensor's own unit.
        own = stop_watching_area._owner_unit(eid, str((_NAMES.get(eid) or {}).get("unit") or ""))
        reach = max(resident.USUAL_SPREADS * found["spread"], floor)
        low, high, near = (
            checks._util.in_unit_of(found["median"] + d, unit, own)
            for d in (-reach, reach, max(found["spread"], floor)))
        middle = checks._util.in_unit_of(found["median"], unit, own)
        sig["usual"] = {"low": low, "high": high, "slack": slack,
                        "step": abs(near - middle)}
    return why


def _usual_said(found: dict, unit: str, floor: float) -> str:
    """The comparison that let a reading go, with its numbers: what it reads
    now (the report may have been made at another moment), what it was set
    beside, and which of the two bars it was under."""
    beside = ("this hour of the week" if found.get("source") == "hour"
              else "every hour measured")
    usual = numfmt.quantity(found["median"], unit)
    off = abs(found["value"] - found["median"])
    if off < floor:
        bar = (f"nearer than {numfmt.quantity(floor, unit, delta=True)}, the smallest "
               "difference brAIn counts")
    else:
        bar = (f"{numfmt.number(abs(found['sigmas']))} spreads away, and "
               f"brAIn looks from {numfmt.number(resident.USUAL_SPREADS)}")
    return (f"When brAIn came to it, it read "
            f"{numfmt.quantity(found['value'], unit)} against a usual {usual} "
            f"for {beside}: {bar}.")


def _settled_rule(eid: str, now: float, once, check_id: str = "",
                  faults: tuple = ()) -> bool:
    """Whether a house rule stands this entity down for the Resident: the
    rule a Wrong on a look's case writes (`exception:resident`), or
    ``check_id``'s (`base.unusual` for a reading). The Resident's covers
    what the Wrong was about: that kind of fault (``faults``,
    `_signal_faults`), and a reading no further out than it was then
    (`past_answers.outgrown`)."""
    house = once("rules", lambda: House(
        {"corrections": corrections.scope_map(now)}), None)
    if not house:
        return False
    if check_id and house.withheld_by(eid, check_id) is not None:
        return True
    return (any(house.withheld_by(eid, "resident", cause=fault) is not None
                for fault in faults or ("",))
            and not past_answers.outgrown(
                eid, findings_store.RESIDENT_SOURCE, _reading_now(eid)))


def _reading_now(eid: str) -> float | None:
    """What an entity reads now, in its own unit, or None for a state that
    is not a number."""
    try:
        value = float((findings_store.LIVE_STATES.get(eid) or {})
                      .get("state"))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _band_units(eid: str, baseline: dict):
    """``(baseline, to)``: an entity's band with its unit read as the owner
    said the sensor reports, and what turns a reading of the entity into
    that unit (#2236, #2239)."""
    label = str((_NAMES.get(eid) or {}).get("unit") or "")
    baseline = stop_watching_area._owner_baseline(eid, baseline, label)
    own, unit = stop_watching_area._owner_unit(eid, label), str(baseline.get("unit") or "")
    return baseline, lambda value: checks._util.in_unit_of(value, own, unit)


def _reading_filed(eid: str) -> dict:
    """What a case about a number is filed with, so a Wrong on it says how
    far out was "not a problem" (`past_answers._answer_covers`):
    ``level``, the reading, and ``explained``, the range from the entity's
    usual to it. A food, water or safety thing nothing has measured yet
    explains its own reading alone; any other explains whatever it reads,
    as it always did. {} for a state that is no number. Never raises."""
    value = _reading_now(eid)
    if value is None:
        return {}
    out: dict = {"level": value}
    try:
        named = _NAMES.get(eid) or {}
        baseline = (baselines.load().get("entities") or {}).get(eid)
        usual = (budget_lane.usual_reading(baseline)
                 if isinstance(baseline, dict) else None)
        anchor = None
        if usual:
            baseline, _in_band = _band_units(eid, baseline)
            own = stop_watching_area._owner_unit(eid, str(named.get("unit") or ""))
            anchor = checks._util.in_unit_of(
                usual[0], str(baseline.get("unit") or ""), own)
        elif corrections.food_floor(eid, device_class=_device_class(eid),
                                    name=str(named.get("name") or "")):
            anchor = value
        span = checks._util.explained_range(
            value, anchor, checks.baseline.min_move(named.get("unit")))
        if span:
            out["explained"] = span
    except Exception as exc:  # noqa: BLE001 — no range is the old answer
        log.debug("could not measure what a case explains: %s", exc)
    return out


# How long a fridge or freezer is warm before a Wrong given at a shorter
# peak (a defrost, a door left open while the shopping went in) stops
# covering it, and how often one that is warm for less is read again.
FOOD_WARM_S = 3600
FOOD_RECHECK_S = 300


async def _food_warm(eid: str, now: float) -> str:
    """"hour" for a fridge or freezer that has been warm
    (`budget_lane.food_warm`) for `FOOD_WARM_S`, "since" for one that is
    warm and has not been for that long, "" for one that is not and for
    anything else. A history that cannot be read is an hour: food is
    raised rather than waited for."""
    value = _reading_now(eid)
    if value is None:
        return ""
    baseline = (await asyncio.to_thread(baselines.load)).get(
        "entities", {}).get(eid)
    if not isinstance(baseline, dict) or budget_lane.kind_of(
            eid, _device_class(eid), baseline) != budget_lane.COLD:
        return ""
    baseline, in_band = _band_units(eid, baseline)

    def warm(raw: float) -> bool:
        return budget_lane.food_warm(in_band(raw), baseline)

    if not warm(value):
        return ""
    history = await look_context_area._recent_history([eid], 1.25 * FOOD_WARM_S / 3600, now)
    if not (history or {}).get(eid):
        return "hour"
    return ("hour" if look_limits.held_for(history[eid], warm, now)
            >= FOOD_WARM_S else "since")


# How near its limit a reading an automation holds may sit, in moves a
# person would notice (`checks.baseline.min_move`): 2 °C or 4 °F, which
# covers a compressor's swing and not a door left open.
CONTROL_MOVES = 4.0
# Above this a temperature is a machine's own heat, whatever switches a fan
# at it, and is looked at as before.
CONTROL_MAX_C = 40.0
# Above this a room is too hot for anybody to be left in.
ROOM_HOT_C = 35.0
# The thermometers that read a room's own air, as the last checks pass read
# them (`checks.thermal._room_air` over the heat model's rooms: in an indoor
# area, and no machine's, no derived reading, none the owner said is not).
# Empty until one has; any other thermometer has the machine's limit.
_ROOM_AIR: set[str] = set()


def _hot_limit_c(eid: str) -> float:
    return ROOM_HOT_C if eid in _ROOM_AIR else CONTROL_MAX_C


# The last `look_limits.CYCLE_S` of raw history a reading was judged on, kept
# `FOOD_RECHECK_S`: a probe reports far more often than that can change.
_RAW_HISTORY: dict[str, tuple[float, list]] = {}


async def _raw_history(eid: str, now: float) -> list:
    """An entity's raw history over `look_limits.CYCLE_S`; [] when it could
    not be read."""
    at, history = _RAW_HISTORY.get(eid) or (0.0, [])
    if not 0 <= now - at < FOOD_RECHECK_S:
        history = (await look_context_area._recent_history([eid], look_limits.CYCLE_S / 3600, now)
                   or {}).get(eid) or []
        for old in [e for e, (t, _h) in _RAW_HISTORY.items()
                    if now - t >= FOOD_RECHECK_S]:
            del _RAW_HISTORY[old]
        _RAW_HISTORY[eid] = (now, history)
    return history


async def _controlled_hold(eid: str, now: float) -> str:
    """Why a reading asks nobody anything because an automation is holding
    it, or "".

    Holding it is read, never assumed: every automation that is on and
    compares this sensor with a limit has what it switches answering and a
    limit that reads as a number now, the reading is within `CONTROL_MOVES`
    of one, and it went past that limit and back in the last
    `look_limits.CYCLE_S`; for food, a limit it usually sits by. A plug that
    stopped answering, a compressor that no longer pulls it back, and a
    limit that is really an alarm all fail one of those. A fridge or freezer
    above the highest limit it cycles at for `FOOD_WARM_S`, or warm for that
    long by its own usual (`_food_warm`), is not being held either."""
    rules = look_context_area._HELD_TO.get(eid)
    value = _reading_now(eid)
    if not rules or value is None:
        return ""
    unit = stop_watching_area._owner_unit(eid, look_context_area._unit_of(eid))
    celsius = (checks._util.in_unit_of(value, unit, "°C")
               if numfmt.temperature_unit(unit) else None)
    if celsius is None and _device_class(eid) != "humidity":
        return ""
    if celsius is not None and celsius > _hot_limit_c(eid):
        return ""
    live = findings_store.LIVE_STATES
    limits: list[tuple[float, dict]] = []
    for rule in rules:
        if (live.get(rule["rule"]) or {}).get("state") != "on":
            continue
        limit = shadow.limit(rule["limit"], _reading_now)
        if limit is None or any(_is_silent(live.get(a) or {})
                                for a in rule["acts"]):
            return ""
        limits.append((limit, rule))
    margin = CONTROL_MOVES * checks.baseline.min_move(unit)
    baseline = _bands(now).get(eid)
    if budget_lane.kind_of(eid, _device_class(eid),
                           baseline) == budget_lane.COLD:
        # Food is held only at a limit it usually sits by: a freezer that
        # has begun to go past its warm alarm and back is not one.
        usual = checks._util.in_unit_of(
            budget_lane.usual_reading(baseline)[0],
            str(_band_units(eid, baseline)[0].get("unit") or ""), unit)
        limits = [row for row in limits if abs(usual - row[0]) <= margin]
    if not any(abs(value - limit) <= margin for limit, _r in limits):
        return ""
    history = await _raw_history(eid, now)
    limits = [row for row in limits if look_limits.cycles(history, row[0])]
    if not limits:
        return ""
    limit, rule = min(limits, key=lambda row: abs(value - row[0]))
    if abs(value - limit) > margin:
        return ""
    if celsius is not None and celsius <= budget_lane.COLD_USUAL_MAX_C + 2:
        top = max(row[0] for row in limits)
        if (value > top and look_limits.held_for(
                history, lambda v: v > top, now) >= FOOD_WARM_S) \
                or await _food_warm(eid, now) == "hour":
            return ""
    return (f"“{rule['alias']}” switches it at "
            f"{numfmt.reading(limit, unit)}, and the reading is going up "
            "and down around that")


# The entities' own bands (`baselines`), read again this often: which food,
# water and heat a signal is about is asked on every tick, and the bands are
# measured once a night.
_BANDS: dict = {"at": 0.0, "entities": {}}
BANDS_KEEP_S = 300


def _bands(now: float) -> dict:
    if not 0 <= now - float(_BANDS["at"]) < BANDS_KEEP_S:
        try:
            rows = baselines.load().get("entities") or {}
        except Exception as exc:  # noqa: BLE001 — the rest is told without
            log.debug("could not read the baselines: %s", exc)
            rows = {}
        _BANDS.update(at=now, entities=rows)
    return _BANDS["entities"]


# The `binary_sensor` classes that say somebody may be in danger and are not
# on the safety lane: "unsafe", and a heat alarm.
DANGER_CLASSES = frozenset({"safety", "heat"})


def _thermometer(eid: str) -> bool:
    return eid.startswith("sensor.") and (
        _device_class(eid) == "temperature"
        or bool(numfmt.temperature_unit(look_context_area._unit_of(eid))))


def _pressing(signal: dict, now: float) -> bool:
    """A signal no allowance slows, no wait holds and nothing lets go once
    a look has sent it on: one the never-ignore guard floors (safety,
    protected, hot, a leak or freeze producer), one on the safety lane (a
    lock, a door, a leak, smoke) or a detector of `DANGER_CLASSES`, food
    storage or water, a figure for carbon monoxide, smoke or a leaking gas
    that was or is above its usual (`_bad_air`), a temperature that was or
    is past the freezing limit, or hotter than `_hot_limit_c` and than its
    own usual (how a plug or a charger overheating reads, or a room nobody
    should be left in), and a person's own reply."""
    eid = str(signal.get("subject") or "")
    klass = _device_class(eid)
    if (signal.get("kind") == "reply" or resident.never_ignore(signal)[0]
            or resident_look_area._on_safety_lane(signal)
            or (klass in DANGER_CLASSES and eid.startswith("binary_sensor."))):
        return True
    baseline = _bands(now).get(eid)
    if (budget_lane.kind_of(eid, klass, baseline)
            and not budget_lane.water_content(eid, klass)):
        return True
    # And a fridge by its name, whatever its band says: one too new to have a
    # band, or one that swings a lot.
    named = _NAMES.get(eid) or {}
    if _thermometer(eid) and corrections.named_for_food(
            eid, f"{named.get('name') or ''} {named.get('device_name') or ''}"):
        return True
    # As it reads now, and as it did when the signal was made (a measured
    # one says it in the band's unit).
    then = resident.move_of(signal)[1]
    if then is not None and signal.get("kind") == "baseline":
        then = checks._util.in_unit_of(
            then, str((baseline or {}).get("unit") or ""),
            stop_watching_area._owner_unit(eid, look_context_area._unit_of(eid)))
    return any(_dangerous_temperature(eid, value, baseline)
               or _bad_air(eid, value, baseline, now)
               for value in (_reading_now(eid), then))


# How far above its usual carbon monoxide says something: 5 ppm, in each
# unit it is reported in. `checks.baseline.min_move`'s figure for ppm (50)
# is a move of carbon dioxide.
CO_MOVES = {"ppm": 5.0, "ppb": 5000.0, "mg/m³": 6.0, "μg/m³": 6000.0}


def _bad_air(eid: str, value: float | None, baseline, now: float) -> bool:
    """Whether a reading is carbon monoxide, smoke or a leaking gas
    (`budget_lane.air_figure`) above this sensor's usual range, by the
    measure `_settled_why` calls usual. One that has always read the same is
    compared with that, and one nothing has measured with none at all."""
    klass, unit = _device_class(eid), look_context_area._unit_of(eid)
    if value is None or not budget_lane.air_figure(eid, klass, unit):
        return False
    baseline = baseline if isinstance(baseline, dict) else {}
    found = baselines.deviation(value, baseline, baselines.hour_of_week(
        now, baselines.house_timezone()[0])) or {
            "median": float(baseline.get("value") or 0.0), "spread": 0.0}
    move = checks.baseline.min_move(unit)
    if klass == "carbon_monoxide":
        move = CO_MOVES.get(unit.replace("\u00b5", "\u03bc"), move)
    return value - found["median"] >= max(
        move, resident.USUAL_SPREADS * found["spread"])


def _dangerous_temperature(eid: str, value: float | None, baseline) -> bool:
    """Whether a temperature is past the freezing limit, or above
    `_hot_limit_c` and above this sensor's own usual range."""
    own = stop_watching_area._owner_unit(eid, look_context_area._unit_of(eid))
    if value is None or not numfmt.temperature_unit(own):
        return False
    hot = (checks._util.in_unit_of(value, own, "°C") or 0.0) > _hot_limit_c(eid)
    usual = (budget_lane.usual_reading(baseline)
             if isinstance(baseline, dict) else None)
    if not usual:
        return hot
    baseline, in_band = _band_units(eid, baseline)
    unit, read = str(baseline.get("unit") or ""), in_band(value)
    return (hot and read > usual[0] + max(
        resident.USUAL_SPREADS * usual[1], checks.baseline.min_move(unit))
    ) or checks.baseline.crosses_safety_limit(
        {"state": read, "attributes": {"device_class": "temperature",
                                       "unit_of_measurement": unit}},
        baseline)


# What an ordinary change is: a live signal of these kinds that is not
# `_pressing`. How often it is looked at follows what such looks come to
# (`look_limits.look_every`). A row a rule filed has a deadline
# (`triage.SHOW_AFTER_S`) and is never one.
ORDINARY_KINDS = frozenset({"state", "baseline", "appliance", "trace_error",
                            "override"})


def _ordinary(signal: dict, now: float) -> bool:
    """Whether this is an ordinary change. Never a thermometer with no usual
    range yet: nothing says what it keeps cold."""
    eid = str(signal.get("subject") or "")
    return (not signal.get("finding_ts")
            and signal.get("kind") in ORDINARY_KINDS
            and not (_thermometer(eid) and budget_lane.usual_reading(
                _bands(now).get(eid) or {}) is None)
            and not _pressing(signal, now))


# How long an ordinary reading is outside its usual range before a look is
# spent on it: a moment past its band and back is no question for a model.
# {entity: (until, the reading, a noticeable move)}.
OUTSIDE_S = 20 * 60
_OUTSIDE: dict[str, tuple[float, float, float]] = {}
ALREADY_LET_GO = ("brAIn looked at this since it left its usual range and "
                  "let it go, and it has gone no further")


def _still_waiting(signal: dict, now: float) -> bool:
    """Whether this reading is waiting out `OUTSIDE_S`. One that moves on
    by a noticeable amount is judged again at once, and one that has come to
    press (`_pressing`: it reached freezing) is not held."""
    eid = str(signal.get("subject") or "")
    if (eid not in _OUTSIDE or signal.get("kind") not in ("state", "baseline")
            or signal.get("finding_ts") or _pressing(signal, now)):
        return False
    until, level, step = _OUTSIDE[eid]
    value = _reading_now(eid)
    if now >= until or value is None or abs(value - level) >= step:
        del _OUTSIDE[eid]
        return False
    return True


async def _outside_long_enough(live: list[dict], now: float
                               ) -> tuple[list[dict], list[dict], list[dict]]:
    """``(to look at, waiting, let go)`` of the signals `_settled_moves`
    kept. Only a reading it marked with its ``usual`` range waits, and only
    while its history says it has been outside it for less than `OUTSIDE_S`;
    a history that cannot be read holds nothing. One that a look let go
    since it went outside is let go again, unless it went further."""
    ready, waiting, gone = [], [], []
    verdicts = None
    for sig in live:
        usual = sig.pop("usual", None)
        eid = str(sig.get("subject") or "")
        value = _reading_now(eid)
        history = (await _raw_history(eid, now)
                   if usual and value is not None else [])
        if not history:
            ready.append(sig)
            continue
        out = look_limits.held_for(
            history, lambda v, u=usual: not u["low"] < v < u["high"], now)
        if out < OUTSIDE_S:
            _OUTSIDE[eid] = (now + OUTSIDE_S - out, value, usual["step"])
            waiting.append(sig)
            continue
        if verdicts is None:
            verdicts = await asyncio.to_thread(outcomes.load_rows)
        again = resident.settled_move(
            sig, sig.get("sigmas"), slack=usual["slack"], repeats=1,
            dismissed=outcomes.dismissed_moves(verdicts, eid, now - out))
        (gone if again == "dismissed" else ready).append(sig)
    return ready, waiting, gone


async def _controlled_holds(live: list[dict], now: float) -> dict[str, str]:
    """`_controlled_hold` for the subjects of these signals that may be let
    go at all (`resident.never_ignore`)."""
    out: dict[str, str] = {}
    for sig in live:
        eid = str(sig.get("subject") or "")
        if eid in look_context_area._HELD_TO and eid not in out \
                and not resident.never_ignore(sig)[0]:
            why = await _controlled_hold(eid, now)
            if why:
                out[eid] = why
    return out


async def _food_past_wrong(signal: dict, now: float) -> str:
    """`_food_warm` for a signal an earlier Wrong covers, or "" where none
    does and where the Wrong was given on food already warm for an hour
    (``food_warm`` on the ledger): that one is about exactly this."""
    entry = await asyncio.to_thread(resident_cases_area._wrong_covering, signal)
    if entry is None or entry.get("food_warm") is True:
        return ""
    return await _food_warm(str(signal.get("subject") or ""), now)


def _signal_faults(signal: dict) -> tuple[str, ...]:
    """The kinds of fault a signal could be about (`answers.FAULTS`): the
    first look's own word (`resident.FIRST_LOOK_SCHEMA`'s `fault`), else
    what the entity reads now — a sensor that gives a number has not gone
    silent, and one that gives nothing has no odd reading."""
    said = answers_mod.clean_fault((signal or {}).get("fault"))
    if said:
        return (said,)
    eid = str((signal or {}).get("subject") or "")
    if _is_silent(findings_store.LIVE_STATES.get(eid)):
        return ("silent",)
    if _reading_now(eid) is None:
        return ("state",)
    return (("reading", "battery") if _device_class(eid) in (
        "battery", "signal_strength") else ("reading",))


def _note_closure(entity: str, now: float | None = None) -> None:
    """Remember a closure the bus saw, for the camera grant. Capped, aged."""
    now = time.time() if now is None else now
    CLOSURE_SUBJECTS[entity] = now
    for old, at in list(CLOSURE_SUBJECTS.items()):
        if now - at > CLOSURE_SUBJECT_TTL_S:
            CLOSURE_SUBJECTS.pop(old, None)
    while len(CLOSURE_SUBJECTS) > MAX_CLOSURE_SUBJECTS:
        CLOSURE_SUBJECTS.pop(min(CLOSURE_SUBJECTS, key=CLOSURE_SUBJECTS.get), None)


def _note_safety(event_type: str, data: dict) -> None:
    """Remember that a leak, smoke, CO or gas sensor has tripped, and file it.

    The event bus's raw hook. Two jobs, and the second is the one that
    matters.

    **It keeps the index the `act` verdict reads** — `SAFETY_SUBJECTS`, what
    is tripped NOW, recorded at the moment the bus admitted the event and
    pruned, because a fetch inside the attention loop is the thing this
    design exists to avoid.

    **And a TRANSITION into a tripped state starts the safety lane**
    (`_safety_trip`), which files a critical case and notifies with no
    model, no credential, no budget and no day cap in the way. Before this
    a tripped leak sensor reached a phone only if a Haiku look ran, parsed
    and answered exactly `act` — and the real floor was `watch`, because
    the never-ignore guard matched words in the signal's kind and a bus
    signal's kind is `state`. A model may add context to a leak afterwards;
    it may not decide whether anybody hears about it. A transition OUT is
    the sensor saying it is over, which `_safety_clear` writes on the card
    and uses to stop the reminders. A sensor that goes `unavailable` said
    no such thing (a leak detector under water stops answering), so the
    trip stands until it reports a reading again (`_safety_silent`).

    Synchronous and never awaits: it runs inside the bus's socket pump, so
    the lane is a task scheduled onto the loop that pump is already on.
    """
    if event_type != "state_changed" or not isinstance(data, dict):
        return
    entity = str(data.get("entity_id") or "").strip()
    new_state = data.get("new_state")
    if not entity or not isinstance(new_state, dict):
        return
    attrs = new_state.get("attributes")
    attrs = attrs if isinstance(attrs, dict) else {}
    if signals.RegistryContext.is_closure(entity, attrs):
        _note_closure(entity)
    klass = signals.RegistryContext.safety_class(attrs)
    if not klass:
        return
    now = time.time()
    tripped = _is_tripped(new_state)
    old_state = data.get("old_state")
    was = _is_tripped(old_state) if isinstance(old_state, dict) else False
    silent = _is_silent(new_state)
    # No old state is an entity Home Assistant has just added: its restart,
    # or the sensor's integration reloading, in the middle of a leak.
    back = not isinstance(old_state, dict) or _is_silent(old_state)
    if tripped:
        SAFETY_SUBJECTS[entity] = now
    elif not silent:
        # A leak detector going dry is the sensor saying it is over, so the
        # subject stops being one rather than ageing out — the opposite
        # direction to every other index in this file, and for the same
        # reason that made the trip hot in the first place.
        SAFETY_SUBJECTS.pop(entity, None)
    for old, at in list(SAFETY_SUBJECTS.items()):
        if now - at > SAFETY_SUBJECT_TTL_S:
            SAFETY_SUBJECTS.pop(old, None)
    while len(SAFETY_SUBJECTS) > MAX_SAFETY_SUBJECTS:
        SAFETY_SUBJECTS.pop(min(SAFETY_SUBJECTS, key=SAFETY_SUBJECTS.get), None)
    if tripped and not was:
        _schedule_safety(entity, _safety_trip(entity, klass, new_state, now,
                                              back=back))
    elif was and silent:
        _schedule_safety(entity, _safety_silent(entity, new_state, now))
    elif not tripped and not silent and (was or back):
        _schedule_safety(entity, _safety_clear(entity, new_state, now,
                                               back=back))


def _is_tripped(state: dict | None) -> bool:
    return isinstance(state, dict) and str(state.get("state") or "").strip(
        ).lower() in signals.HOT_SAFETY_STATES


def _is_silent(state: dict | None) -> bool:
    """Whether a state row says the sensor is not reporting, which is
    neither a trip nor the end of one."""
    return isinstance(state, dict) and str(state.get("state") or "").strip(
        ).lower() in (*signals.REAPPEARED_FROM, "none", "")


# The lane's tasks, held so the loop cannot collect one mid-flight — a bare
# `create_task` is only weakly referenced, and a leak whose case was
# garbage-collected before it was filed is the failure this lane exists for.
_SAFETY_TASKS: set = set()
# One sensor's changes are taken in the order they happened: a leak that
# dries while its first message is still being sent was cleared before the
# reminders it should stop had started. Per sensor, so one slow send never
# holds another sensor's trip.
_SAFETY_LOCKS: dict[str, asyncio.Lock] = {}


def _schedule_safety(entity: str, coro) -> None:
    async def in_turn() -> None:
        async with _SAFETY_LOCKS.setdefault(entity, asyncio.Lock()):
            await coro

    try:
        task = asyncio.get_running_loop().create_task(in_turn())
    except RuntimeError:
        # No running loop: a test driving the hook alone, or a pump being
        # torn down. The coroutine is closed rather than leaked; the index
        # above is still written, which is what a test of the hook reads.
        coro.close()
        return
    _SAFETY_TASKS.add(task)
    task.add_done_callback(_SAFETY_TASKS.discard)


# One case per TRIP, not per sensor. A detector that chatters on and off
# inside this window is one event — a leak cable that is wet and wicking
# reports `on`/`off` for minutes — and a second card about it is noise
# that teaches somebody to swipe the third one away. Past the window, a
# new trip is a new case, whatever happened to the last one: a person who
# dismissed Tuesday's leak has not dismissed Friday's.
SAFETY_DEBOUNCE_S = 300
# Entity → {"at": when the trip was filed, "ts": the case's id, "over":
# the sensor has reported clear since}. In memory:
# losing it on a restart costs at most one extra card for a sensor that is
# still chattering, and the other direction (a stamp read off disk wrongly
# suppressing a real trip) is the one this lane may not have. The card
# itself is found again in the store (`_safety_card`).
SAFETY_TRIPS: dict[str, dict] = {}
SAFETY_STATE: dict = {"filed": 0, "repeats": 0, "cleared": 0,
                      "fallback": 0, "last_at": 0, "last_error": ""}
SAFETY_LABELS = {"moisture": "Water leak", "smoke": "Smoke",
                 "carbon_monoxide": "Carbon monoxide", "gas": "Gas"}
SAFETY_FIX = ("Go and look. brAIn does not act on smoke, water or gas on its "
              "own — a playbook you accepted in Needs you is what "
              "closes a valve.")


def _safety_case_row(entity: str, klass: str, state: dict,
                     when: float, finer: str = "") -> dict:
    """The case one trip files, written deterministically.

    The TEXT carries the local date and time, which is what makes each trip
    its own row: the store dedupes by normalised text against every status
    and the settled ledger, so a fixed sentence ("Friendly → on") made the
    second leak on the same sensor a duplicate of the first for ever, and a
    dismissal of Tuesday's leak silently swallowed every later one.
    """
    attrs = state.get("attributes") if isinstance(state.get("attributes"),
                                                  dict) else {}
    name = str(attrs.get("friendly_name") or entity).strip()[:80]
    local = _local_now(when)
    # Spelled out rather than `%-d`, which glibc understands and musl —
    # the image's libc — does not promise to.
    clock = numfmt.house_clock(local.hour, local.minute, local.strftime(finer))
    stamp = f"{local:%a} {local.day} {local:%b}, {clock}"
    label = SAFETY_LABELS.get(klass, "Safety sensor tripped")
    text = f"{label} detected by {name} ({stamp})"
    return {
        "text": text,
        "claim": text,
        "detail": (f"{name} reported {state.get('state')} at {stamp}. This "
                   "was sent the moment the sensor tripped, without waiting "
                   "for anything to look at it."),
        "kind": "problem",
        "severity": "critical",
        "stakes": "high",
        "confidence": 1.0,
        "entity_id": entity,
        "fixable": False,
        "source": SAFETY_SOURCE,
        "source_title": "Safety sensors",
        "evidence": [{"entity": entity, "value": str(state.get("state") or ""),
                      "when": stamp}],
        "actions": [dict(resident_look_area.SAFETY_ACTION)],
        "fix": SAFETY_FIX,
    }


def _safety_card(entity: str) -> dict | None:
    """The card this sensor's last trip filed, or None once somebody ended
    it. After a restart `SAFETY_TRIPS` is empty, so the newest safety card
    about the sensor in the store is the one."""
    trip = SAFETY_TRIPS.get(entity)
    if trip:
        return findings_store.get(int(trip.get("ts") or 0))
    return next((f for f in findings_store.list_all()
                 if f.get("source") == SAFETY_SOURCE
                 and f.get("entity_id") == entity), None)


def _safety_unended(entity: str) -> dict | None:
    """`_safety_card`, only while the sensor has not said that trip is
    over. After a restart of brAIn, that is while its reminders stand."""
    row = _safety_card(entity)
    if row is None:
        return None
    trip = SAFETY_TRIPS.get(entity)
    if trip and not trip.get("over"):
        return row
    return row if int(row["ts"]) in notify_router.load_escalations() else None


async def _safety_again(entity: str, row: dict, state: dict,
                        when: float) -> None:
    """The same trip, reported again: said on its card, and its reminders
    stand again if a clear in between had stopped them."""
    SAFETY_STATE["repeats"] += 1
    (SAFETY_TRIPS.get(entity) or {}).pop("over", None)
    ts = int(row["ts"])
    # The reminders first: a full disk refuses the note on the card.
    if row.get("status") == "open" and _notify_route("safety").phones:
        await asyncio.to_thread(notify_router.begin_escalation, [row],
                                float(ts))
    await asyncio.to_thread(
        findings_store.annotate, ts,
        f"The sensor reported {state.get('state')} again at "
        f"{_clock_at(when)}.")


async def _safety_trip(entity: str, klass: str, state: dict,
                       when: float, back: bool = False) -> dict | None:
    """File and announce one trip. Never raises; returns the case or None.

    No gate is asked, deliberately: a credential, the automatic switch and
    the usage budget all exist to stop brAIn SPENDING, and this spends
    nothing. Escalation is `notify_router.tier_of`'s — `critical` with the
    `safety` producer's `now` urgency — so it goes through quiet hours and
    climbs the reminder ladder like every other escalating row. With no
    notify service configured it still reaches Home Assistant, as a
    persistent notification, because "nobody configured a phone" is not a
    reason for a leak to be reported to nobody. Neither is a card that could
    not be written (`_safety_unfiled`).
    """
    filed, new = None, False
    try:
        prior = SAFETY_TRIPS.get(entity)
        if prior and when - float(prior.get("at") or 0) < SAFETY_DEBOUNCE_S:
            row = await asyncio.to_thread(findings_store.get,
                                          int(prior.get("ts") or 0))
            # A snooze put off that trip, not the next one.
            if row is not None and float(row.get("snoozed_until") or 0) <= when:
                await _safety_again(entity, row, state, when)
                return None
        if back:
            # A sensor that was tripped, dropped off the network and came
            # back tripped is one leak: while its reminders still run, the
            # card already filed is the card.
            row = await asyncio.to_thread(_safety_unended, entity)
            if row is not None and when - float(row["ts"]) \
                    < notify_router.ESCALATION_S[-1]:
                await _safety_again(entity, row, state, when)
                return None
        new = True
        for finer in ("", ":%S", ":%S.%f"):
            # This minute can be on a card already: one somebody answered, or
            # another sensor's of the same name.
            filed = await asyncio.to_thread(
                findings_store.add_case,
                _safety_case_row(entity, klass, state, when, finer), when=when)
            if filed is not None:
                break
        else:
            SAFETY_STATE["repeats"] += 1
            return None
        SAFETY_TRIPS[entity] = {"at": when, "ts": int(filed["ts"])}
        SAFETY_STATE["filed"] += 1
        SAFETY_STATE["last_at"] = int(when)
        log.warning("safety lane: %s", filed["text"])
        await _tell_now(filed)
        return filed
    except Exception as exc:  # noqa: BLE001 — never let a pump task raise
        SAFETY_STATE["last_error"] = str(exc)[:200]
        log.warning("safety lane failed for %s: %s", entity, exc)
        said = SAFETY_TRIPS.get(entity) or {}
        if filed is None and ((new and said.get("ts")) or when
                              - float(said.get("at") or 0) >= SAFETY_DEBOUNCE_S):
            SAFETY_TRIPS[entity] = {"at": when, "ts": 0}
            await _safety_unfiled(_safety_case_row(entity, klass, state, when),
                                  when)
        return None


def _gated(rows: list[dict]) -> list[dict]:
    """A checks pass's rows as they are filed: through `triage.gate`, except
    a `checks.DIRECT` rule's, which goes on the list as the rule wrote it.
    No mute, record or look stands between it and a person."""
    out = triage.gate([r for r in rows
                       if r.get("source") not in checks.DIRECT_SOURCES])
    for row in rows:
        if row.get("source") in checks.DIRECT_SOURCES:
            out.append({**row, "status": "open", "claim": row["text"],
                        "triage": {"verdict": "elevated", "run_id": "",
                                   "reason": row["text"],
                                   "at": int(time.time()),
                                   "wrote_fix": bool(row.get("fix"))}})
    return out


def _for_a_look(created: list[dict]) -> list[dict]:
    """The rows the first look judges: every one but a `checks.DIRECT`."""
    return [f for f in created
            if f.get("source") not in checks.DIRECT_SOURCES]


async def _tell_now(row: dict) -> None:
    """Send what a rule filed by itself, with no look and nobody asked: to
    the phones safety goes to, and in Home Assistant's own notifications
    while no phone is chosen for everything, as it always was."""
    if not _findings_notify_target()[0]:
        await _safety_fallback_notice(row)
        if not _notify_route("safety").phones:
            return
    await dispatch_area._announce_findings([row])


async def _announce_direct(created: list[dict]) -> None:
    """Send what a `checks.DIRECT` rule filed now, as the safety lane sends
    a trip: to the phone, or failing that Home Assistant's own notification."""
    for row in created:
        if row.get("source") in checks.DIRECT_SOURCES:
            await _tell_now(row)


# --- a fault that is a state held for minutes ----------------------------
#
# A checks pass is hours apart, so a rule about minutes says what it watches
# (`checks.watches`: an entity, how long, and a test of its state). The bus
# starts a clock when the state goes over and runs that one check when the
# time is up; it runs it again when the state comes back while a card is
# open, so the card goes with the fault, and when a reading that has a
# `level` has got a `step` worse than when it was last said. A rule may say
# with `still` that a state it has a card about has not come back yet (a
# freezer under its line and not cold): one dip then neither runs the check
# nor forgets how bad it was when it was said. The check itself
# decides every time: nothing here files a row on its own.
WATCHED: dict[str, dict] = {}
# A check that found nothing when the time was up (the reading dipped, the
# camera went from dark to frozen) is asked once more after this.
WATCH_AGAIN_S = 15 * 60
_WATCH_TASKS: dict[str, asyncio.Task] = {}


def _note_watches(snapshot: dict, now: float) -> None:
    """Take up what the last checks pass says to watch, keeping the clocks
    that are running."""
    try:
        found = checks.watches(snapshot)
    except Exception as exc:  # noqa: BLE001 — the passes still look
        log.warning("could not read what to watch between passes: %s", exc)
        return
    for eid in list(WATCHED):
        if eid not in found:
            WATCHED.pop(eid)
    states = snapshot.get("states") or {}
    for eid, row in found.items():
        WATCHED[eid] = {**row, **{
            k: v for k, v in (WATCHED.get(eid) or {}).items()
            if k in ("since", "told")}}
        _note_watched(eid, states.get(eid), now)


def _note_watched(eid: str, state, now: float) -> None:
    """One watched entity's state, off the bus or a pass. Never awaits."""
    row = WATCHED.get(eid)
    if row is None:
        return
    over = row["over"](state if isinstance(state, dict) else {})
    if over is None:
        return
    if over and not row.get("since"):
        row["since"] = now
        _watch_task(f"{eid} held", _watch_held(eid, row["check"], now))
    elif not over:
        had, said = row.pop("since", None), row.get("told") is not None
        if said and row["still"](state):
            return
        row.pop("told", None)
        if had or said:
            _watch_task(f"{eid} over", _watch_over(eid, row["check"]))
    elif over and row.get("told") is not None \
            and row["level"](state) >= row["told"] + row["step"]:
        _watch_task(f"{eid} worse", _run_watched(row["check"]))


def _watch_task(key: str, coro) -> None:
    """One task of a kind per entity: one still waiting stands."""
    old = _WATCH_TASKS.get(key)
    if old is not None and not old.done():
        coro.close()
        return
    try:
        _WATCH_TASKS[key] = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:        # no loop: a pump being torn down
        coro.close()


async def _watch_held(eid: str, check_id: str, since: float) -> None:
    """The state went over: wait the check's time out, and ask it, for as
    long as the state stays over and no card is about it yet."""
    wait = float((WATCHED.get(eid) or {}).get("hold_s") or 0)
    for pause in (wait, WATCH_AGAIN_S):
        await asyncio.sleep(pause)
        row = WATCHED.get(eid) or {}
        if row.get("since", since) != since:
            # It came back and went over again: its own time from then.
            since = row["since"]
            await asyncio.sleep(max(0.0, since + wait - time.time()))
            row = WATCHED.get(eid) or {}
        if not row.get("since") or eid in await asyncio.to_thread(
                _watched_cards, check_id):
            return
        await _run_watched(check_id)


async def _watch_over(eid: str, check_id: str) -> None:
    """The state is back: the check runs again if a card is about it."""
    if eid in await asyncio.to_thread(_watched_cards, check_id):
        await _run_watched(check_id)


def _watched_cards(check_id: str) -> dict[str, dict]:
    """The rows one check has on file, by entity: a snoozed one too, which
    is still about something that is over."""
    return {str(f.get("entity_id") or ""): f
            for f in findings_store.list_all()
            if f.get("source") == checks.source_for(check_id)
            and f.get("status") != "ignored"}


def _telling_cards(check_id: str) -> dict[str, dict]:
    """The ones that send a worse reading again (`_say_worse`), so nothing
    else has to: on the list, and not put away."""
    return {eid: f for eid, f in _watched_cards(check_id).items()
            if f.get("status") in ("open", "needs_you")
            and not findings_store.is_snoozed(f)}


async def _run_watched(check_id: str) -> None:
    """One check now: filed, cleared and sent as a pass would. Never raises."""
    # A pass already running reads the same house: this one waits for it.
    while CHECKS_STATE["running"]:
        await asyncio.sleep(5)
    try:
        started = time.time()
        snapshot = await checks.snapshot.collect(started)
        result = checks.run_all(snapshot, started, only=[check_id])
        if check_id not in result["ran"]:
            log.info("%s could not look between passes: %s", check_id,
                     result["skipped"].get(check_id)
                     or result["errors"].get(check_id) or "")
            return
        created, _cleared = await asyncio.to_thread(
            todo_area._file_one_check, check_id, result["findings"],
            snapshot)
        _offer_findings(_for_a_look(created), started)
        await _announce_direct(created)
        await _say_worse(snapshot, created)
    except Exception as exc:  # noqa: BLE001 — the next pass looks again
        log.warning("could not run %s between passes: %s", check_id, exc)


async def _say_worse(snapshot: dict, created: list[dict]) -> None:
    """A card whose reading got a `step` worse since it was last said is sent
    once more; one just filed (or first seen after a restart) is said as it
    is now."""
    states = snapshot.get("states") or {}
    new = {int(f.get("ts") or 0) for f in created}
    for eid, row in list(WATCHED.items()):
        if not row.get("level"):
            continue
        card = (await asyncio.to_thread(_watched_cards, row["check"])).get(eid)
        level = row["level"](states.get(eid) or {}) if card else None
        if level is None:
            continue
        told = row.get("told")
        if told is None or int(card["ts"]) in new:
            row["told"] = level
        elif level >= told + row["step"]:
            row["told"] = level
            if eid in await asyncio.to_thread(_telling_cards, row["check"]):
                await _announce_direct([card])


async def _safety_unfiled(row: dict, when: float) -> None:
    """Say a trip whose card could not be written (a full disk): on the
    phone, or failing that in Home Assistant's own notifications. Once,
    with no reminders, because there is no card whose answer ends them."""
    said = {**row, "ts": int(when), "status": "open"}
    heard: dict = {}
    await notify_area._send_notification([said], kind="escalate", heard=heard)
    if not (heard and all(heard.values())):
        await _safety_fallback_notice(said)


async def _safety_fallback_notice(filed: dict) -> None:
    """Home Assistant's own notification, for a house with no notify target
    or one whose notify target did not take the message."""
    import ha_data
    said = (await asyncio.to_thread(findings_store.outbound, [filed])
            or [filed])[0]
    title = "brAIn: " + str(said.get("text") or "")[:120]
    fix = said.get("fix") or (
        SAFETY_FIX if filed.get("source") == SAFETY_SOURCE else "")
    message = "\n\n".join(
        str(part) for part in (said.get("detail"), fix) if part) or title
    delivery = deliveries.new_id()
    try:
        await ha_data.call_core_service(
            "persistent_notification", "create",
            {"title": title, "message": message,
             "notification_id": f"brain_safety_{int(filed.get('ts') or 0)}"},
            timeout=15)
        SAFETY_STATE["fallback"] += 1
    except Exception as exc:  # noqa: BLE001 — the case is on the list
        SAFETY_STATE["last_error"] = str(exc)[:200]
        log.warning("safety lane: could not create a persistent "
                    "notification: %s", exc)
        _record_notice(delivery, title, message, filed, error=str(exc))
        return
    _record_notice(delivery, title, message, filed)


def _record_notice(delivery: str, title: str, message: str, filed: dict,
                   error: str = "") -> None:
    """The safety lane's persistent notification, in the delivery ledger.

    Synchronous on purpose: it is one append, and the lane runs on the
    bus pump's loop where a thread hop buys nothing. Never raises —
    `deliveries.record` does not."""
    deliveries.record("notice", delivery_id=delivery,
                      service="persistent_notification", title=title,
                      body=message, rows=[filed], ok=not error, error=error)


async def _safety_silent(entity: str, state: dict, when: float) -> None:
    """A tripped sensor stopped reporting. That is not a clear: the card
    says so and the reminders stand. Never raises."""
    try:
        row = await asyncio.to_thread(_safety_card, entity)
        if row is None:
            return
        SAFETY_TRIPS.setdefault(entity, {"at": float(row["ts"]),
                                         "ts": int(row["ts"])}).pop("over", None)
        await asyncio.to_thread(
            findings_store.annotate, int(row["ts"]),
            f"The sensor stopped reporting at {_clock_at(when)}, so brAIn "
            "cannot tell whether it is over.")
    except Exception as exc:  # noqa: BLE001 — see `_safety_trip`
        SAFETY_STATE["last_error"] = str(exc)[:200]
        log.debug("safety lane: %s went silent: %s", entity, exc)


async def _safety_clear(entity: str, state: dict, when: float,
                        back: bool = False) -> bool:
    """The sensor reported clear: say so on the card and stop the ladder.
    ``back`` is a sensor that was not reporting until now, which every one
    is after a restart, so it only ends a trip that is still unended.

    The case is NOT cleared, which is the one place this lane parts from
    `clear_resolved`: a leak that dried by itself still came from
    somewhere, and a smoke alarm that stopped is not evidence there was no
    smoke — somebody still owes it a look. What stops is the reminders,
    because a phone told three more times about a sensor that says it is
    over is being argued with.
    """
    try:
        card = await asyncio.to_thread(
            _safety_unended if back else _safety_card, entity)
        if card is None:
            return False
        ts = int(card["ts"])
        SAFETY_TRIPS.setdefault(entity, {"at": float(ts), "ts": ts})["over"] = True
        stamp = _clock_at(when)
        # The reminders first: a card that cannot be written (a full disk)
        # is no reason to go on about a sensor that is dry.
        await asyncio.to_thread(notify_router.stop_escalation, ts)
        row = await asyncio.to_thread(
            findings_store.annotate, ts,
            f"The sensor reported {state.get('state') or 'clear'} at {stamp}.")
        if row is not None:
            SAFETY_STATE["cleared"] += 1
        return row is not None
    except Exception as exc:  # noqa: BLE001 — see `_safety_trip`
        SAFETY_STATE["last_error"] = str(exc)[:200]
        log.debug("safety lane clear for %s failed: %s", entity, exc)
        return False


async def _safety_over(row: dict) -> bool:
    """Whether the sensor a safety reminder is about reads clear now: it
    cleared while brAIn or Home Assistant was not running, so no change
    ever said so. Home Assistant not answering is not a clear."""
    entity = str(row.get("entity_id") or "")
    if row.get("source") != SAFETY_SOURCE or not entity:
        return False
    import ha_data  # noqa: PLC0415 — deferred, as `_send_notification`
    # In turn with the sensor's own changes, or a trip that lands between
    # the reading and the clear has its reminders stopped by it.
    async with _SAFETY_LOCKS.setdefault(entity, asyncio.Lock()):
        try:
            state = await ha_data.entity_state(entity)
        except Exception as exc:  # noqa: BLE001 — the reminder stands
            log.debug("could not read %s before a reminder: %s", entity, exc)
            return False
        if state is None or _is_tripped(state) or _is_silent(state):
            return False
        await _safety_clear(entity, state, time.time())
        return True


def _safety_case_for(signal: dict) -> int:
    """The id of the live case the lane filed for this signal's trip, or 0."""
    trip = SAFETY_TRIPS.get(str((signal or {}).get("subject") or "")) or {}
    ts = int(trip.get("ts") or 0)
    if not ts:
        return 0
    try:
        return ts if findings_store.get(ts) is not None else 0
    except Exception:  # noqa: BLE001
        return 0


def _is_safety_signal(signal: dict) -> bool:
    """Whether this signal is about a safety sensor that is tripped now."""
    return str(signal.get("subject") or "") in SAFETY_SUBJECTS


_KNOWN_ENTITIES: dict = {"at": 0.0, "ids": frozenset()}
_SIGNAL_CTX: dict = {"at": 0.0, "ctx": signals.EMPTY_CONTEXT}
# Entity ids as Home Assistant writes them, for READING the memory document
# rather than for validating anything: `ha_data.is_entity_id` is the
# authority wherever an id is acted on, and nothing here acts on one.
_MEMORY_ENTITY_RE = re.compile(r"\b[a-z_]{3,}\.[a-z0-9_]{2,}\b")


def _known_entity_ids() -> frozenset[str]:
    """The entity ids brAIn already holds a fact about.

    A callable rather than a set because the answer changes while the bus
    runs — a fact filed this afternoon is what makes this evening's state
    change worth a line in a batch — and a listener holding a snapshot from
    boot would be deaf to every one of them.

    Read off the memory document and the facts ledger, which is where those
    facts are, and cached for the bus's own context interval: this walks a
    32 KB file and a JSON store, and the bus asks once every five minutes.
    Every way of failing answers with what it had, because "I could not
    look" is not "brAIn knows nothing about this house" — and the cost of
    the wrong answer here is one state change that did not become a line.
    """
    now = time.time()
    if now - float(_KNOWN_ENTITIES["at"]) < eventbus.CTX_REFRESH_S:
        return _KNOWN_ENTITIES["ids"] | understanding_area._world_known_ids()
    text = ""
    try:
        text = _read_shared_memory()
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read memory for the known-entity set: %s", exc)
    try:
        text += "\n" + "\n".join(
            str(f.get("text") or "") for f in knowledge_store.list_facts())
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the facts ledger: %s", exc)
    if not text.strip():
        return _KNOWN_ENTITIES["ids"] | understanding_area._world_known_ids()
    _KNOWN_ENTITIES["ids"] = frozenset(_MEMORY_ENTITY_RE.findall(text.lower()))
    _KNOWN_ENTITIES["at"] = now
    # And the entities a confident `world_model` reading ranked as worth
    # watching: a water valve nobody has written a fact about yet is still
    # the thing a leak night is about.
    return _KNOWN_ENTITIES["ids"] | understanding_area._world_known_ids()
