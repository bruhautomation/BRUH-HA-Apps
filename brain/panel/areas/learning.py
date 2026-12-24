"""What the learning loops say about themselves: rhythm, curiosity, routines, one-offs."""
from __future__ import annotations

import asyncio
import json
import logging
import time

import appliances
import baselines
import capture
import closures
import curiosity
import engine
import features
import garden_facts
import health
import hypotheses
import intents
import journal
import knowledge_store
import manual_ledger
import memory_history
import milestones
import onboarding
import proposals
import rhythm
import routines
import settings_store
import thermal
from categories import ANALYST_SYSTEM, CARD_SCHEMA

import areas.briefs as briefs_area
import areas.card_runs as card_runs_area
import areas.notify as notify_area
import areas.offers as offers_area
import areas.resident_look as resident_look_area
import areas.schedule as schedule_area
from areas.options import (
    ANALYST_MAX_TURNS, MEMORY_DIR, _answer, eff_model, eff_timeout_s,
)
from areas.common import _claude, _clean_strings, _record_usage, _submit_memory
from areas.jobs import JOBS, _set_job

log = logging.getLogger("brain")


def _rhythm_diagnostics() -> dict:
    """When this house is measured to stir, and what the brief did with it."""
    try:
        measured = rhythm.profile()
    except Exception as exc:  # noqa: BLE001 — a dev checkout has no store
        return {"error": str(exc)[:120]}
    on, fallback = briefs_area._brief_enabled()
    return {
        "days": measured.get("days", 0),
        "weekday": measured.get(rhythm.WEEKDAY, {}),
        "weekend": measured.get(rhythm.WEEKEND, {}),
        "brief_enabled": on,
        "brief_fallback_hour": fallback,
        "brief_last_sent": int(notify_area.BRIEF_STATE["last_sent"]),
        "brief_last_reasons": len(notify_area.BRIEF_STATE["last_reasons"]),
        "brief_last_error": notify_area.BRIEF_STATE["last_error"],
    }


# A study request older than this that has not started was never picked
# up: requests run one after another, and five onboarding sessions of the
# longest allowed length end well inside it.
STUDY_WAIT_S = 6 * 3600


def _learning_diagnostics(curious: dict | None = None,
                          settings: dict | None = None,
                          now: float | None = None) -> dict:
    """When each learning loop last PRODUCED something, for the health
    verdict's stall rule (`health._learning_problems`): curiosity's last
    answer that was filed, the newest study that finished (a built-in
    topic's stamp, or a session the journal says ended well), and the
    consolidator's newest change to memory. `off` is the household's
    switch (⚙ › Features › Learning loop; curiosity also has its own
    option), and a loop switched off is never flagged. `since` is the
    oldest memory version kept, so a loop that has never produced anything
    is judged against how long brAIn has been learning.

    Curiosity and study also say whether they had anything to do (`idle`)
    and, when they did, what is holding them (`holding`, a sentence), so a
    quiet loop is not called stalled (#1925, #1926). Study runs only when
    someone asks (the `brain.study` service, the ask bar, a chat, `brain
    learn`): nothing schedules it, so a long gap is nobody asking. It is
    due when a request has waited without starting or a session asked for
    in the last fortnight failed. Curiosity is due when the manual-action
    ledger holds a question it may ask (`curious["due"]`) or an asking in
    the fortnight failed; with every subject settled or waiting for more
    evidence it had nothing to wonder about. The consolidator keeps the
    plain rule. Never raises: a store that cannot be read is a field left
    out."""
    now = time.time() if now is None else now
    if curious is None:
        curious = _curiosity_diagnostics()
    window = now - health.LEARNING_STALL_DAYS * 86400
    try:
        learning = features.learning_on()
    except Exception:  # noqa: BLE001 — unreadable is on, the visible way
        learning = True
    out: dict = {"curiosity": {"off": not (learning and offers_area._curiosity_enabled())},
                 "study": {"off": not learning},
                 "consolidator": {"off": not learning}}
    failed_asks: list[dict] = []
    try:
        log_rows = curiosity.load().get("log") or []
        filed = [int(r.get("ts") or 0) for r in log_rows
                 if r.get("filed") in ("memory", "hypothesis")
                 or r.get("status") in ("explained", "guessed")]
        if filed:
            out["curiosity"]["last"] = max(filed)
        failed_asks = [r for r in log_rows if r.get("status") == "failed"
                       and int(r.get("ts") or 0) >= max(
                           window, out["curiosity"].get("last", 0))]
    except Exception as exc:  # noqa: BLE001
        log.debug("learning: curiosity unreadable: %s", exc)
    if isinstance(curious, dict) and "due" in curious:
        cur = out["curiosity"]
        cur["idle"] = not curious["due"] and not failed_asks
        cur["holding"] = ""
        if curious["due"]:
            try:
                cur["holding"] = resident_look_area._resident_gate(
                    settings if settings is not None
                    else settings_store.load())
            except Exception as exc:  # noqa: BLE001
                log.debug("learning: run gate unreadable: %s", exc)
            if not cur["holding"] and hypotheses.budget() <= 0:
                cur["holding"] = ("every slot for brAIn's guesses is taken "
                                  "by one waiting for an answer in Needs you, "
                                  "and it asks nothing new until one is "
                                  "answered or expires")
        if not cur["holding"] and failed_asks:
            why = str(failed_asks[-1].get("error") or "").strip()
            cur["holding"] = ("its last asking failed" if len(failed_asks) == 1
                              else f"its last {len(failed_asks)} askings failed")
            cur["holding"] += (
                f" ({journal.scrub(why)[:160]})" if why else "")
    try:
        topics = json.loads((MEMORY_DIR / "curriculum.json").read_text(
            encoding="utf-8"))
        stamps = [int((v or {}).get("ts") or 0) for v in topics.values()
                  if isinstance(v, dict)]
        if any(stamps):
            out["study"]["last"] = max(stamps)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        study = out["study"]
        runs = [r for r in journal.tail(journal.MAX_LINES)
                if r.get("source") == "study"]
        ended = [int(float(r.get("ts") or 0)) for r in runs if r.get("ok")]
        if ended:
            study["last"] = max(study.get("last", 0), max(ended))
        failed = [r for r in runs if not r.get("ok")
                  and float(r.get("ts") or 0) >= max(window,
                                                     study.get("last", 0))]
        try:
            waiting = [p.stat().st_mtime for p in
                       onboarding.STUDY_REQUESTS_DIR.glob("*.json")]
        except OSError:
            waiting = []
        stuck = [t for t in waiting if now - t > STUDY_WAIT_S]
        study["idle"] = not failed and not stuck
        study["holding"] = ""
        if stuck:
            study["holding"] = (
                f"{len(stuck)} study request{'' if len(stuck) == 1 else 's'} "
                f"from {health._day(min(stuck))} never started, so nothing is "
                "picking requests up (the study watcher)")
        elif failed:
            why = str(failed[-1].get("error") or "").strip()
            study["holding"] = (
                "the last study session asked for failed" if len(failed) == 1
                else f"the last {len(failed)} study sessions asked for failed")
            study["holding"] += (
                f" ({journal.scrub(why)[:160]})" if why else "")
    except Exception as exc:  # noqa: BLE001
        log.debug("learning: study activity unreadable: %s", exc)
    try:
        kept = memory_history.versions()
        if kept:
            since = int(kept[0].get("ts") or 0)
            for row in out.values():
                row["since"] = since
        made = [int(v.get("ts") or 0) for v in kept
                if v.get("kind") == "consolidation"]
        if made:
            out["consolidator"]["last"] = max(made)
    except Exception as exc:  # noqa: BLE001
        log.debug("learning: memory history unreadable: %s", exc)
    return out


def _curiosity_quiet_reason(curious: dict | None, now: float) -> str:
    """Why curiosity has nothing to ask, in a sentence a person can act on
    (the stall rule calls a loop with nothing due idle, and idle must still
    say why: #1906)."""
    if not isinstance(curious, dict) or curious.get("error"):
        return "What it is waiting on could not be read."
    evidence = curious.get("evidence") or {}
    if not curious.get("manual_actions"):
        return ("It asks why somebody used a control by hand, and nobody has "
                "been seen doing that in the app or by voice in the last "
                f"{int(manual_ledger.KEEP_DAYS)} days; a wall switch does not "
                "say who pressed it.")
    if evidence.get("state") == "collecting":
        note = str(evidence.get("note") or "").strip().rstrip(".")
        return ("It is still collecting what people do by hand"
                + (f" ({note})." if note else "."))
    if curious.get("holding"):
        return f"It is waiting: {str(curious['holding']).rstrip('.')}."
    total = int(curious.get("curious_total") or 0)
    if not total:
        return ("Nothing people do by hand happens often enough, at about "
                "the same time, to ask about.")
    said = ("It has already asked about the one thing people do by hand "
            "that it can see." if total == 1 else
            f"It has already asked about all {total} things people do by "
            "hand that it can see.")
    if int((curious.get("counts") or {}).get("unknown") or 0):
        said += (" One it could not work out is asked again after "
                 f"{curiosity.RETRY_EVENTS} more presses.")
    try:
        window = now - health.LEARNING_STALL_DAYS * 86400
        unknown = [r for r in curiosity.load().get("log") or []
                   if r.get("status") == "unknown"
                   and int(r.get("ts") or 0) >= window]
    except Exception:  # noqa: BLE001 — the sentence before is the answer
        unknown = []
    if unknown:
        said += (f" In the last {health.LEARNING_STALL_DAYS} days it asked "
                 f"{len(unknown)} and could not work "
                 f"{'it' if len(unknown) == 1 else 'any of them'} out.")
    return said


def _learning_quiet(now: float | None = None) -> list[dict]:
    """Each learning loop that has produced nothing for
    `health.LEARNING_STALL_DAYS`, said under ⚙ › Features › Learning loop,
    where the household reads what brAIn learned (#1906): a stalled one
    with the health verdict's own sentence, and one with nothing to do with
    what it is waiting on. A loop that is off says so. Nothing while the
    Learning loop itself is off: the switch says that."""
    now = time.time() if now is None else now
    try:
        if not features.learning_on():
            return []
    except Exception:  # noqa: BLE001 — unreadable is on, the visible way
        pass
    curious = _curiosity_diagnostics()
    rows = _learning_diagnostics(curious, now=now)
    problems = {p["id"]: p for p in
                health._learning_problems({"learning": rows}, now)}
    limit = health.LEARNING_STALL_DAYS * 86400
    out: list[dict] = []
    def sentence(words: str) -> str:
        # "brAIn" keeps its spelling at the start of a sentence.
        return words if words.startswith("brAIn") else \
            words[:1].upper() + words[1:]

    for name, (what, _unit, _fix) in health.LEARNING_LOOPS.items():
        row = rows.get(name) or {}
        head = sentence(what)
        if row.get("off"):
            if name == "curiosity":
                out.append({"loop": name, "stalled": False,
                            "text": f"{head} are off: “Ask why you did "
                                    "something” is off in the add-on's "
                                    "configuration."})
            continue
        last, since = int(row.get("last") or 0), int(row.get("since") or 0)
        if last and now - last <= limit:
            continue
        if not last and not (since and now - since > limit):
            continue
        problem = problems.get(f"learning:{name}")
        if problem:
            out.append({"loop": name, "stalled": True,
                        "text": f"{sentence(str(problem.get('what') or ''))}. "
                                f"{problem.get('fix') or ''}".strip()})
            continue
        when = (f"nothing since {health._day(last)}" if last
                else "nothing yet")
        if name == "curiosity":
            why = _curiosity_quiet_reason(curious, now)
        elif name == "study":
            why = ("A study session runs only when somebody asks for one, "
                   "and nobody has.")
        else:
            why = ""
        out.append({"loop": name, "stalled": False,
                    "text": f"{head}: {when}. {why}".strip()})
    return out


def _curiosity_diagnostics() -> dict:
    """What brAIn is curious about, what it has asked, and what it learned.

    Pure over the two stores, and every failure reads as a sentence
    rather than taking the payload down: six sections and a note about
    the seventh is a screen somebody can read, where a 500 is not
    (`house.py`'s rule).
    """
    try:
        on = offers_area._curiosity_enabled()
        tz, _name = baselines.house_timezone()
        now = time.time()
        ledger = manual_ledger.load()
        store = curiosity.load()
        found = manual_ledger.candidates(ledger, tz, now)
        ranked = curiosity.worth_asking(found, store, now, tz)
        return {
            "enabled": on,
            "evidence": manual_ledger.progress(ledger, now),
            "manual_actions": len(ledger.get("rows") or []),
            "budget": {"per_day": curiosity.MAX_PER_DAY,
                       "per_week": curiosity.MAX_PER_WEEK,
                       **curiosity.spent(store, now, tz)},
            # Empty when there is room; a sentence when there is not.
            "holding": curiosity.budget_reason(store, now, tz),
            "counts": curiosity.counts(store),
            # Capped, and the count beside it, so an over-long queue says
            # what it is not showing rather than disagreeing more quietly
            # (the memory queue's rule).
            "curious_about": ranked[:8],
            "curious_total": len(ranked),
            # What it may ask now or once today's or this week's question
            # is spent: the learning stall rule's "had something to do".
            "due": sum(1 for r in ranked if r.get("why") or r.get("hold")),
            "learned": curiosity.recent(store, 8),
        }
    except Exception as exc:  # noqa: BLE001 — a section that took the
        # report down would be worse than the section being a sentence.
        return {"error": str(exc)[:200]}


def _routines_diagnostics() -> dict:
    """What the habit miner has to work with, and what it makes of it.

    A tab with nothing on it looks the same whether the miner found no
    habit or the ledger has been empty since March because the listener
    that fills it stopped — and "I could not look" versus "there was
    nothing" is the distinction every check in this add-on carries.
    """
    try:
        payload = routines.load()
    except Exception as exc:  # noqa: BLE001 — a dev checkout has no store
        return {"error": str(exc)[:120]}
    rows = payload.get("rows") or []
    try:
        tz, _name = baselines.house_timezone()
        found = len(routines.mine(payload, tz))
    except Exception as exc:  # noqa: BLE001
        return {"presses": len(rows), "error": str(exc)[:120]}
    return {
        "presses": len(rows),
        "entities": len({r.get("entity_id") for r in rows if r.get("entity_id")}),
        "automated_keys": len(payload.get("automated") or {}),
        "oldest": min((r.get("ts") or 0) for r in rows) if rows else 0,
        "newest": max((r.get("ts") or 0) for r in rows) if rows else 0,
        "would_propose": found,
        "min_days": routines.MIN_DAYS,
        "min_share": routines.MIN_SHARE,
    }


def _proposals_diagnostics() -> dict:
    try:
        rows = proposals.listing()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:120]}
    return {**proposals.counts(rows),
            "settled": len(proposals.settled_keys()),
            # A trial with no report behind it is what 1.42.0 shipped, so
            # the two numbers are reported apart: "3 trialling, 0 with a
            # result" is the shape of that failure and is unreadable from
            # a single count.
            "trial_results": sum(1 for r in rows if r.get("trial_result")),
            "trials_due": sum(1 for r in rows if proposals.trial_due(r)),
            # See CONDITIONS_STATE: a pattern brAIn will not act on is
            # reported here rather than as a card nobody can answer.
            "conditions": dict(offers_area.CONDITIONS_STATE),
            # The one-offs are not proposals and are counted apart: an
            # armed one is waiting on the house rather than on anybody.
            "intents": _intents_diagnostics(),
            # An empty Proposals tab reads the same whether nobody has
            # asked for scenes or every ask was refused.
            "scenes": dict(offers_area.SCENES_STATE)}


def _intents_diagnostics() -> dict:
    try:
        rows = intents.listing()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:120]}
    now = time.time()
    return {
        "armed": sum(1 for r in rows if r.get("status") == "armed"),
        "fired": sum(1 for r in rows if r.get("status") == "fired"),
        "refused": sum(1 for r in rows if r.get("status") == "refused"),
        # An armed one-off past its fortnight is the shape of a sentence
        # about something that already happened, and it is a label rather
        # than a deletion — see `intents.expired`.
        "overdue": sum(1 for r in rows if intents.expired(r, now)),
        "queued": intents.pending(),
        "max_armed": intents.MAX_ARMED,
        "ttl_days": intents.INTENT_TTL_DAYS,
    }


# ---------------------------------------------------------------------------
# Milestone cards — the day a measurement first has an answer
# ---------------------------------------------------------------------------

def _milestone_payloads() -> dict:
    """Each measurement's own file, for the predicates that need the rows.

    The aggregate carries counts; three of the seven ask something the
    counts cannot answer (which closures have a full day of watching,
    what each room's time constant is, what each machine idles at), and
    a store that will not load is an empty payload rather than a failed
    pass — its predicate then reads it as not ready, which is the honest
    answer to "I could not look".
    """
    loaders = {"rhythm": rhythm.load, "baselines": baselines.load,
               "thermal": thermal.load, "closures": closures.load,
               "appliances": appliances.load, "habits": routines.load}
    out = {}
    for name, load in loaders.items():
        try:
            out[name] = load()
        except Exception as exc:  # noqa: BLE001 — one store, not the pass
            log.debug("milestones: could not read %s: %s", name, exc)
            out[name] = {}
    return out


def _milestone_job_id(mile_id: str) -> str:
    return f"milestone-{mile_id}"


async def _offer_milestones(now: float, states: dict | None = None) -> int:
    """Queue a card for every milestone that has just become true.

    Runs in the checks pass, after the nightly build has had its chance
    to write the stores — the same place every other producer is called,
    because "what has become knowable" is a question about the same
    snapshot the checks just read. `states` are that pass's, which is
    where the garden's season is read (`garden_facts.season_end`).
    """
    snapshot = await card_runs_area._house_snapshot(now)
    payloads = await asyncio.to_thread(_milestone_payloads)
    payloads["garden"] = garden_facts.season_end(states or {}, now) or {}
    due = await asyncio.to_thread(milestones.due, snapshot, payloads, now)
    queued = 0
    # A card built from its own figures (the garden's season) is no run,
    # so it answers to none of a run's gates: written and settled here.
    for entry in [e for e in due if e.get("card")]:
        try:
            await asyncio.to_thread(
                milestones.save_card, entry["id"], entry["card"],
                entry["mark"], entry["made_because"], now)
            queued += 1
            log.info("milestone: wrote the %s card (%s)",
                     entry["id"], entry["made_because"])
        except Exception as exc:  # noqa: BLE001 — one card, not the pass
            log.warning("milestone %s could not be written: %s",
                        entry["id"], exc)
    # Every other milestone card is a Claude run, so it answers to the
    # same three gates scheduled generation does, and nothing is settled
    # by a pass that could not run: a milestone is armed until a card
    # exists, so a paused house simply gets the card on the pass after it
    # is unpaused.
    if resident_look_area._resident_gate(settings_store.load()):
        return queued
    for entry in [e for e in due if not e.get("card")]:
        if schedule_area._enqueue(_milestone_job_id(entry["id"]), kind="milestone",
                    milestone=entry["id"], prompt=entry["prompt"],
                    mark=entry["mark"], because=entry["made_because"],
                    title=entry["title"]):
            queued += 1
            log.info("milestone: queued a card for %s (%s)",
                     entry["id"], entry["made_because"])
    return queued


async def _run_milestone(job_id: str) -> None:
    """One milestone card: the store's numbers, one analyst turn, one file.

    It shares the generation queue like a fix run, and its run takes a
    SCHEDULED seat on the Claude run queue (`run_queue`), which is the
    bound across every run the panel makes — and it uses `run_analyst`
    (reading tools only) for the reason every unattended run does.
    """
    job = JOBS.get(job_id, {})
    mile_id = str(job.get("milestone") or "")
    entry = milestones.get(mile_id)
    if entry is None:
        _set_job(job_id, state="error", error="unknown milestone")
        return
    try:
        _set_job(job_id, state="generating", error="")
        result = await _claude(
            engine.run_analyst, job.get("prompt") or "", ANALYST_SYSTEM,
            eff_model(), eff_timeout_s(), ANALYST_MAX_TURNS, "card",
            job="milestone", schema=CARD_SCHEMA)
        _record_usage(result, job_id)
        if not result.get("ok"):
            raise RuntimeError(result.get("error") or "generation failed")
        obj = _answer(result)
        if not obj or not obj.get("title"):
            raise RuntimeError("Claude returned an unparseable card")
        card = await asyncio.to_thread(
            milestones.save_card, mile_id, obj, job.get("mark") or {},
            str(job.get("because") or ""))
        # What the run says it learned, through the same door a card's
        # `learned` goes: the knowledge ledger (so nothing is announced
        # twice) and then the memory inbox. A milestone is the moment a
        # measurement first has an answer, and the sentence the model
        # wrote about that answer was requested by the contract and
        # dropped on the floor. Its findings stay dropped on purpose —
        # the milestone frame tells it never to turn this into a problem
        # report.
        run_id = capture.run_id_from(result.get("meta") or {})
        for fact in _clean_strings(obj.get("learned"), 3, 500):
            _, created = await asyncio.to_thread(
                knowledge_store.add_fact, fact, "insights",
                f"milestone:{mile_id}")
            if created:
                await _submit_memory(fact, run_id=run_id or "", record=True)
        _set_job(job_id, state="done", error="")
        log.info("milestone card written: %s (%s)", mile_id, card["title"])
    except Exception as exc:  # noqa: BLE001 — job errors surface in the UI
        # Deliberately NOT settled: a milestone whose card failed is a
        # milestone nobody has been told about, and the next pass should
        # try again. The settled key is written by `save_card`, which is
        # to say by success and nothing else.
        log.warning("milestone %s failed: %s", mile_id, exc)
        journal.record("insight", journal.classify({"ok": False, "error": str(exc)}),
                       error=str(exc), extra={"id": job_id})
        _set_job(job_id, state="error", error=str(exc)[:500])
