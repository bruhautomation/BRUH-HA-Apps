"""The deep doctor and the rehearsal."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import addon_options
import checks
import doctor
import journal
import rehearsal
from categories import (
    ANALYST_SYSTEM, SYSTEM_PROMPT, build_orientation_prompt, build_prompt,
    get_category,
)

import areas.diagnostics as diagnostics_area
import areas.findings as findings_area
import areas.jobs as jobs_area
import areas.knowledge as knowledge_area
import areas.proposing as proposing_area
import areas.undo as undo_area
from areas.options import eff_history_days, eff_model
from areas.common import (
    _json_body, _queue_memory_fact, _read_shared_memory, _record_usage,
)
from areas.jobs import _job_active, _set_job

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# The deep doctor — every face, one real round trip each
# ---------------------------------------------------------------------------
# `brain doctor` says whether the plumbing is connected; this says whether
# each face works end to end on this install. It is opt-in and costed and
# NEVER on a timer — the design page's own words, and the same rule the
# auth re-check follows for the same reason: a real Claude turn spent on a
# question nobody is asking is a turn spent forever.
#
# It rides the generation queue like a fix run does, so one deep run is in
# flight at a time. Its stages call the engine from `doctor.py` directly
# rather than through `run_queue` — a press somebody made, a handful of
# short runs — so they take no seat there; the queue's bound is on what
# the server itself starts.
DOCTOR_JOB = "doctor-deep"
DOCTOR_STATE: dict = {"running": False, "started_at": 0,
                      "stages": [], "last": None, "kind": ""}


def _doctor_hooks() -> "doctor.Hooks":
    """The panel's own implementations, handed to the stages.

    Three of the eight stages act on stores the server owns, and this is
    the whole of how they reach them: `_end_finding` is the ending every
    button and every To-do tick already goes through, `_undo_finding` is
    what the toast's Undo calls, and `_consolidate_now` is the same
    subprocess the Memory tab's button starts. A deep run that used copies
    of those would be testing the copies.
    """
    async def ws(commands: list[dict]):
        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
        import aiohttp  # noqa: PLC0415
        async with aiohttp.ClientSession() as session:
            return await ha_data._ws_commands(session, commands)

    return doctor.Hooks(
        end_finding=findings_area._end_finding,
        undo_finding=lambda entry: asyncio.to_thread(undo_area._undo_finding, entry),
        queue_memory=_queue_memory_fact,
        # The queue AND the facts store: the deep check's probe is read
        # into the store within the minute, and a cleanup that took it out
        # of the inbox and the document left a fact behind every run read.
        drop_memory=knowledge_area._unqueue_fact,
        inbox_pending=knowledge_area._inbox_pending,
        memory_text=_read_shared_memory,
        consolidate=knowledge_area._consolidate_now,
        record_usage=_record_usage,
        ws=ws,
        model=eff_model(),
        options=addon_options.snapshot() or {},
    )


def _doctor_busy() -> str:
    """Which of the three self-checks is running or waiting its turn:
    `deep`, `rehearse`, `sweep`, or "". A press sits on the generation
    queue behind whatever card or fix is being made, and a check that is
    only waiting read as one that never started: the button came back with
    last time's result, and a second press queued a second run."""
    if DOCTOR_STATE["running"]:
        return DOCTOR_STATE["kind"] or "deep"
    for job, kind in ((DOCTOR_JOB, "deep"), (REHEARSE_JOB, "rehearse"),
                      (SWEEP_JOB, "sweep")):
        if _job_active(job):
            return kind
    return ""


def _doctor_queued() -> bool:
    return bool(_doctor_busy()) and not DOCTOR_STATE["running"]


def _doctor_refusal() -> str:
    """Why a second press starts nothing, or "" when it may start."""
    what = {"deep": "a deep check", "rehearse": "a rehearsal",
            "sweep": "a clear-up"}.get(_doctor_busy())
    if not what:
        return ""
    return what + (" is already waiting to start" if _doctor_queued()
                   else " is already running")


def _queue_doctor(job_id: str, kind: str) -> None:
    DOCTOR_STATE.update(stages=[], progress={}, started_at=int(time.time()))
    _set_job(job_id, kind=kind, state="queued", error="")
    jobs_area.QUEUE.put_nowait(job_id)


def _doctor_payload() -> dict:
    """What `GET /api/doctor/deep` answers, running or not."""
    busy = _doctor_busy()
    return {
        "running": bool(busy),
        "kind": busy,
        "queued": _doctor_queued(),
        "started_at": DOCTOR_STATE["started_at"],
        "stages": DOCTOR_STATE["stages"],
        "last": DOCTOR_STATE["last"] or doctor.load() or None,
        "stage_catalog": [{"name": s["name"], "title": s["title"],
                           "proves": s["proves"]} for s in doctor.STAGES],
    }


async def _run_doctor_deep(job_id: str) -> None:
    """One deep run, on the generation queue's worker."""
    DOCTOR_STATE.update(running=True, kind="deep", stages=[],
                        started_at=int(time.time()))
    _set_job(job_id, state="generating", error="")
    try:
        def progress(payload: dict) -> None:
            DOCTOR_STATE["stages"] = payload["stages"]

        payload = await doctor.run_deep(_doctor_hooks(), progress=progress)
        DOCTOR_STATE.update(stages=payload["stages"], last=payload)
        await asyncio.to_thread(doctor.save, payload)
        _set_job(job_id, state="done", error="")
        log.info("deep doctor: %s (%s)", payload["verdict"],
                 ", ".join(f"{k} {v}" for k, v in payload["counts"].items()))
    except Exception as exc:  # noqa: BLE001 — the report is the product
        log.warning("deep doctor failed: %s", exc)
        _set_job(job_id, state="error", error=str(exc)[:500])
    finally:
        DOCTOR_STATE.update(running=False, kind="")
        diagnostics_area.publish_diagnostics()


async def h_doctor_deep_get(request: web.Request) -> web.Response:
    return web.json_response(_doctor_payload())


async def h_doctor_deep_start(request: web.Request) -> web.Response:
    """Start one. A second caller gets the one already running.

    409 with the live job's id rather than a collision, the way BRight's
    Claude jobs answer a second press: both presses are watching the same
    run, and starting a second would put two Claude invocations in flight
    against a subscription that allows one.
    """
    refusal = _doctor_refusal()
    if refusal:
        return web.json_response(
            {"error": refusal, "job": DOCTOR_JOB, **_doctor_payload()},
            status=409)
    _queue_doctor(DOCTOR_JOB, "doctor")
    return web.json_response({"started": True, "job": DOCTOR_JOB,
                              **_doctor_payload()})


# ---------------------------------------------------------------------------
# The rehearsal — planted defects on the real house
# ---------------------------------------------------------------------------
REHEARSE_JOB = "doctor-rehearse"
SWEEP_JOB = "doctor-sweep"


def _rehearsal_hooks() -> "rehearsal.Hooks":
    """The panel's write, remove and snapshot, handed to the rehearsal.

    `_apply_accepted` and `_remove_automation` are the two halves of what
    an accepted proposal does; using them here is what makes a rehearsal a
    real round trip of the writer rather than a test of a copy of it.
    """
    async def write(row: dict):
        return await proposing_area._apply_accepted(row)

    async def remove(entry_id: str, entity_id: str = ""):
        written, failure = await proposing_area._remove_automation(entry_id, entity_id or "")
        return written is not None, failure

    async def snapshot():
        return await checks.snapshot.collect(time.time())

    async def ws(commands: list[dict]):
        """`_ws_calls`, not `_ws_commands`: these commands CHANGE things.

        A successful `input_number/delete` answers `result: null`, which
        `_ws_commands` hands back as the same `None` that means the call
        failed — so a clean cleanup reported that Home Assistant would
        not delete the helper it had just deleted.
        """
        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
        import aiohttp  # noqa: PLC0415
        async with aiohttp.ClientSession() as session:
            return await ha_data._ws_calls(session, commands)

    return rehearsal.Hooks(write=write, remove=remove, snapshot=snapshot,
                           analyst=_rehearsal_analyst, ws=ws,
                           options=addon_options.snapshot() or {})


async def _rehearsal_analyst(planted: list[dict]) -> dict:
    """The automations card's own prompt, run once, persisting nothing.

    It goes through `build_orientation_prompt` and `ANALYST_SYSTEM` — the
    same builders `_search_run` uses — because what is being measured is
    the prompt people actually get. What it does NOT do is save a card,
    file its findings or queue its `learned` facts: a self-test that left
    a card behind would be reporting on a house it had changed.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    cat = get_category(rehearsal.ANALYST_CATEGORY)
    if cat is None:
        return {"ok": False, "findings": [],
                "error": f"there is no {rehearsal.ANALYST_CATEGORY} category "
                         "in this build"}
    try:
        orientation = await ha_data.collect_orientation(question=None)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "findings": [],
                "error": f"could not collect the orientation map: {exc}"}
    framing = dict(question=None, feedback=[],
                   hypothesis_budget=0, knowledge="", previous=None,
                   findings="")
    prompt = rehearsal.analyst_prompt(planted, build_orientation_prompt, cat,
                                      orientation, framing)
    model = eff_model()
    answer = await asyncio.to_thread(rehearsal.run_analyst, prompt,
                                     ANALYST_SYSTEM, model)
    _record_usage(answer.get("result") or {}, "doctor-rehearsal")
    answer.pop("result", None)
    if answer.get("ok"):
        return answer
    # The floor the card has and this did not. `_generate` slides a failed
    # or turn-exhausted search onto the snapshot path, so a card always
    # appears; the rehearsal ran only the search half and scored a
    # turn-exhausted run as `ran: false`, precision and recall both null.
    # That is a measurement of a path no card ever takes alone — and it
    # reported the analyst as not having run on a house where a card
    # would have been produced. `fallback` is carried rather than hidden,
    # the same way the journal records the slide: a rehearsal that keeps
    # taking it is saying something about the search path, and a number
    # with no note on how it was reached is the one nobody can act on.
    log.info("rehearsal: the search run did not land (%s) — falling back to "
             "the snapshot path, as a card would", answer.get("error", ""))
    searched = answer.get("error") or ""
    try:
        bundle = await ha_data.collect_bundle(
            cat, eff_history_days(), question=None)
    except Exception as exc:  # noqa: BLE001
        answer["error"] = (f"{searched}; and the snapshot fallback could "
                           f"not collect the home either: {exc}")
        return answer
    prompt = rehearsal.analyst_prompt(planted, build_prompt, cat, bundle,
                                      framing)
    answer = await asyncio.to_thread(rehearsal.run_analyst, prompt,
                                     SYSTEM_PROMPT, model, False)
    _record_usage(answer.get("result") or {}, "doctor-rehearsal")
    answer.pop("result", None)
    answer["fallback"] = True
    answer["searched_error"] = journal.scrub(searched)[:200]
    return answer


def _rehearsal_payload() -> dict:
    """State, and the offer.

    The plan rides the GET as well as the 428, because the panel has to be
    able to draw the confirmation dialog without first making a request it
    expects to fail. The 428 is still the contract for every other caller —
    the CLI, an automation, anything that POSTs without reading this first —
    and it is what keeps "nothing is created before consent" true of the
    API rather than only of the button.
    """
    protected = (addon_options.snapshot() or {}).get("protected_entities")
    last = rehearsal.load() or None
    busy = _doctor_busy()
    return {
        "running": busy == "rehearse",
        # The sweep is its own press and its own in-flight state: a button
        # that greys itself out while the OTHER one runs is the pair of
        # controls nobody can tell apart.
        "sweeping": busy == "sweep",
        "queued": _doctor_queued(),
        "started_at": DOCTOR_STATE["started_at"],
        "progress": DOCTOR_STATE.get("progress") or {},
        "last": last,
        # Whether there is anything for a sweep to take out, derived HERE
        # rather than in the panel: a control that offers to clear
        # nothing is a control asking to be understood, and two answers
        # to "is there litter" is how the button and the fault row start
        # disagreeing. Off the stored record, never a live snapshot — a
        # registry-and-states collect on every poll of a dialog somebody
        # has open is a read nobody asked for, and the record is what
        # every other surface reports from.
        "leftovers": rehearsal.outstanding(last),
        **rehearsal.plan(protected),
    }


async def _run_rehearsal(job_id: str) -> None:
    DOCTOR_STATE.update(running=True, kind="rehearse", stages=[],
                        progress={}, started_at=int(time.time()))
    _set_job(job_id, state="generating", error="")
    try:
        def progress(payload: dict) -> None:
            DOCTOR_STATE["progress"] = {"step": payload.get("step", ""),
                                        "created": payload.get("created") or []}

        payload = await rehearsal.run(_rehearsal_hooks(), progress=progress)
        await asyncio.to_thread(rehearsal.save, payload)
        DOCTOR_STATE["progress"] = {}
        _set_job(job_id, state="done", error="")
        swept = (payload.get("swept") or {}).get("removed") or []
        if swept:
            log.warning("rehearsal: an earlier run left %s behind; taken "
                        "out before planting", ", ".join(map(str, swept[:8])))
        log.info("rehearsal: %s of %s planted defects found, cleanup %s",
                 (payload.get("checks") or {}).get("found", 0),
                 (payload.get("checks") or {}).get("planted", 0),
                 (payload.get("cleanup") or {}).get("sentence", "?"))
    except Exception as exc:  # noqa: BLE001 — rehearsal.run has its own
        # finally; this is the belt for anything outside it.
        log.warning("rehearsal failed: %s", exc)
        _set_job(job_id, state="error", error=str(exc)[:500])
    finally:
        DOCTOR_STATE.update(running=False, kind="")
        diagnostics_area.publish_diagnostics()


async def h_rehearse_get(request: web.Request) -> web.Response:
    return web.json_response(_rehearsal_payload())


async def h_rehearse_start(request: web.Request) -> web.Response:
    """Start one — but only with consent, and only after saying what for.

    **428 Precondition Required** without `{"consent": true}`, carrying the
    exact list of what would be created. Nothing is written before that
    answer comes back: planting automations in somebody's config is a step
    some people will not want, and an offer they cannot read is not one
    they can decline.
    """
    body = await _json_body(request)
    protected = (addon_options.snapshot() or {}).get("protected_entities")
    offer = await asyncio.to_thread(rehearsal.plan, protected)
    if offer["refused"]:
        return web.json_response(offer, status=409)
    if not body.get("consent"):
        return web.json_response(
            {**offer,
             "error": "a rehearsal creates things in your Home Assistant — "
                      "call again with {\"consent\": true} to go ahead"},
            status=428)
    refusal = _doctor_refusal()
    if refusal:
        return web.json_response(
            {"error": refusal, "job": REHEARSE_JOB, **_rehearsal_payload()},
            status=409)
    _queue_doctor(REHEARSE_JOB, "rehearse")
    return web.json_response({"started": True, "job": REHEARSE_JOB,
                              **offer, **_rehearsal_payload()})


async def _run_sweep(job_id: str) -> None:
    """Take out what an earlier rehearsal left, and plant nothing."""
    DOCTOR_STATE.update(running=True, kind="sweep", stages=[],
                        progress={"step": "clearing up"},
                        started_at=int(time.time()))
    _set_job(job_id, state="generating", error="")
    try:
        out = await rehearsal.sweep_only(_rehearsal_hooks())
        DOCTOR_STATE["progress"] = {}
        _set_job(job_id, state="done", error="")
        log.info("rehearsal sweep: %s", out.get("sentence") or "nothing to do")
    except Exception as exc:  # noqa: BLE001 — `sweep_only` has its own
        # refusals; this is the belt for anything outside them.
        log.warning("rehearsal sweep failed: %s", exc)
        _set_job(job_id, state="error", error=str(exc)[:500])
    finally:
        DOCTOR_STATE.update(running=False, kind="")
        diagnostics_area.publish_diagnostics()


async def h_rehearse_sweep(request: web.Request) -> web.Response:
    """Clear the `brain_test_*` litter, creating nothing.

    **No consent step, because nothing is created.** The 428 on
    `h_rehearse_start` exists because a rehearsal writes automations into
    somebody's config; this only ever removes what `rehearsal.leftovers`
    already sees under brAIn's own prefix — the same scan `brain doctor`
    warns about — so the thing being asked for is the thing being
    removed, and an offer to read would be an offer to re-read the
    warning that sent them here.
    """
    refusal = _doctor_refusal()
    if refusal:
        return web.json_response(
            {"error": refusal, "job": SWEEP_JOB, **_rehearsal_payload()},
            status=409)
    _queue_doctor(SWEEP_JOB, "sweep")
    return web.json_response({"started": True, "job": SWEEP_JOB,
                              **_rehearsal_payload()})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/doctor/deep", h_doctor_deep_get)
    app.router.add_post("/api/doctor/deep", h_doctor_deep_start)
    app.router.add_get("/api/doctor/rehearse", h_rehearse_get)
    app.router.add_post("/api/doctor/rehearse", h_rehearse_start)
    app.router.add_post("/api/doctor/rehearse/sweep", h_rehearse_sweep)
