"""Fix it: the read-only plan, the run that applies it, and the check afterwards."""
from __future__ import annotations

import asyncio
import logging
import os
import time

from aiohttp import web

import automation_writer
import capture
import checks
import engine
import findings_store
import fixer
import interventions
import old_statistics
import outcomes
import plan_ops
import run_queue
import step_edit
import todo_store
import triage
import unfix

import areas.changes as changes_area
import areas.checks as checks_area
import areas.findings as findings_area
import areas.proposing as proposing_area
import areas.resident_look as resident_look_area
import areas.schedule as schedule_area
from areas.options import (
    FIX_JOB_PREFIX, FIX_MAX_TURNS, FIX_TIMEOUT_S, PLAN_JOB_PREFIX,
    PLAN_MAX_TURNS, PLAN_TIMEOUT_S, eff_model, yolo_mode,
)
from areas.common import (
    _claude, _json_body, _read_shared_memory, _record_usage, _submit_memory,
)
from areas.jobs import CHECKS_STATE, JOBS, _set_job

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Fix workers — the plan, and the one path that lets Claude change the house
# ---------------------------------------------------------------------------

# The brief a plan run is handed when a conversation agreed the change.
PLAN_CHANGE_MAX = 600
PLAN_AGREED = (
    "WHAT THE HOMEOWNER AGREED TO, in a conversation with you about this "
    "finding — plan exactly this change, or say plainly why it cannot or "
    "should not be made:\n{change}")


async def _run_plan(job_id: str) -> None:
    """Work out what fixing one finding WOULD change, and change nothing.

    This is what pressing Fix it now buys, and the split is the whole
    point: a tool-enabled run at somebody's house used to start on the
    press, with nothing on screen first about which entity, which file or
    which automation was about to move. So the press buys a sentence, and
    the change waits for a second one.

    It is `run_analyst` and never `run_agent` — read-only by construction
    rather than by instruction, because a prompt that says "change
    nothing" is a promise a model keeps and a tool list is a promise the
    CLI keeps. It claims the `fix` run source like the run it precedes,
    since the Chats rail reads them as one face. It rides the generation
    queue, and the run itself takes a PRESS seat on the Claude run queue
    (`run_queue`) — the bound across every run the panel makes, which is
    what protects a subscription's rate limit now that the generation
    worker is no longer the only thing that spawns one.

    Every ending leaves the row somewhere a person can act: a plan that
    parsed lands on the card as `planned`, and a run that failed puts the
    row back to `open` with the reason, because a finding wedged in
    `planning` is one no button is offered on.
    """
    job = JOBS.get(job_id, {})
    ts = int(job.get("finding_ts") or 0)
    finding = findings_store.get(ts)
    if finding is None:
        _set_job(job_id, state="error", error="that finding is gone")
        return
    try:
        # the route already claimed it on disk — this is the in-memory half
        _set_job(job_id, state="planning", error="")
        change = str(job.get("change") or "").strip()
        # A check that worked out the one edit (`step_edit`, #1686): the
        # plan is that edit, built without a model, unless the person
        # rewrote what the box said.
        maps = (await proposing_area._step_maps() or {}) if finding.get("step_edit") else None
        plan = await asyncio.to_thread(_step_edit_plan, finding, change, maps) \
            or await asyncio.to_thread(old_statistics.plan, finding, change)
        if plan is not None:
            await _store_plan(job_id, ts, plan)
            return
        memory = await asyncio.to_thread(_read_shared_memory)
        prompt = fixer.build_plan_prompt(
            finding, memory=memory,
            protected=automation_writer.protected_patterns(),
            context=(PLAN_AGREED.format(change=change) if change else ""))
        result = await _claude(
            engine.run_analyst, prompt, fixer.PLAN_SYSTEM, eff_model(),
            PLAN_TIMEOUT_S, PLAN_MAX_TURNS, "fix",
            job="fix_plan", schema=fixer.PLAN_SCHEMA, priority=run_queue.PRESS)
        _record_usage(result, job_id)
        if not result["ok"]:
            raise RuntimeError(result["error"] or "the plan run failed")

        plan = fixer.parse_plan(result["text"], result.get("data"))
        await _store_plan(job_id, ts, plan)
    except Exception as exc:  # noqa: BLE001 — job errors surface in the UI
        # No journal line here: `engine._run_cli` already records every `-p`
        # run whatever happened to it, and a second one would count this
        # failure twice — `_run_fix`'s arrangement, for its reason.
        log.warning("planning finding %s failed: %s", ts, exc)
        # Best-effort, and that is load-bearing: this is the error path,
        # and a store write that raised here (a full or read-only /data —
        # `atomic_write` re-raises the OSError) used to escape it and take
        # the generation worker down with it. The job still says why.
        try:
            await asyncio.to_thread(
                findings_store.set_status, ts, "open",
                f"brAIn could not work out what to change: {str(exc)[:400]}")
        except Exception as store_exc:  # noqa: BLE001 — see above
            log.warning("could not put finding %s back to open: %s",
                        ts, store_exc)
        _set_job(job_id, state="error", error=str(exc)[:500])


# The house's services as the last checks pass read them (`step_edit`).
LAST_SERVICES: list[str] = []


def _step_edit_plan(finding: dict, change: str,
                    maps: dict | None = None) -> dict | None:
    """The plan for a check's own edit (`step_edit.plan`), or None: when
    the row carries none, the person wrote a different change, or the
    automation no longer holds the step (then a model plans as before)."""
    edit = finding.get("step_edit")
    if not edit:
        return None
    said = str(finding.get("fix") or "")
    if change and " ".join(change.split()) != " ".join(said.split()):
        return None
    try:
        configs = checks.snapshot.load_configs()
    except Exception as exc:  # noqa: BLE001 — a model plans instead
        log.debug("could not read the automations for a step edit: %s", exc)
        return None
    cfg = next((c for c in configs.get("automations") or []
                if isinstance(c, dict)
                and str(c.get("id")) == str(edit.get("id"))), None)
    # The services Home Assistant has now (the last checks pass): a step
    # removed for calling a missing action is removed only while it is.
    return step_edit.plan(edit, cfg, said, LAST_SERVICES,
                          maps) if cfg else None


async def _store_plan(job_id: str, ts: int, plan: dict) -> None:
    """A parsed plan onto its row: the floors asked, an edit's diff and
    replay added, the job finished, and YOLO's apply when that is on and
    the plan deletes nothing for good."""
    # The floors asked at the plan, and an edit's diff and replay.
    plan = await changes_area._typed_plan_extras(plan)
    row = await asyncio.to_thread(findings_store.set_plan, ts, plan)
    if row is None:
        # The finding was settled, or somebody pressed Cancel, while
        # the run was out. `record_triage`'s rule: a verdict arriving
        # late about a row that has moved on must not drag it back.
        _set_job(job_id, state="done", error="")
        log.info("plan for finding %s arrived after the row moved on", ts)
        return
    _set_job(job_id, state="done", error="")
    log.info("finding %s planned: %s", ts,
             f"{len(plan['steps'])} step(s)" if plan["can_fix"]
             else "brAIn would not make this change itself")
    # YOLO mode: nobody presses Apply, the plan is carried out at once. A plan
    # that deletes something for good (`plan_ops.OWN_OPS`) waits for a person
    # to read it all the same, as any waiting plan does.
    if yolo_mode() and plan.get("can_fix") and not any(
            op["op"] in plan_ops.OWN_OPS for op in plan.get("ops") or []):
        why = await _start_apply(row)
        if why:
            log.info("YOLO mode could not apply finding %s: %s", ts, why)
        else:
            log.info("YOLO mode is applying finding %s's plan", ts)


def _close_fix_window(ts: int, started: float, ended: float) -> None:
    """Stamp the end of a fix run and what it changed, in one write.

    Blocking on purpose — it reads two files — so it is called through a
    thread like every other store write on this path. It never raises: a
    count that could not be taken is a card that says nothing about what
    the run touched, where a raise here would report a fix that worked as
    one that failed.
    """
    try:
        unfix.note_left(started, ended)
        files = len(unfix.journal_entries(started, ended))
        calls = len(unfix.service_calls(started, ended))
    except Exception as exc:  # noqa: BLE001 — accounting, not the fix
        log.debug("could not count what the fix changed: %s", exc)
        files = calls = None
    findings_store.set_fix_window(ts, None, ended, files=files, calls=calls)


async def _run_fix(job_id: str) -> None:
    """Fix one finding, agentically, because somebody pressed Apply on a plan.

    It rides the generation queue, and its run takes a PRESS seat on the
    Claude run queue (`run_queue`): there is no longer one invocation at a
    time across the add-on — the Resident, triage, a Reply and the brief
    all spawn runs of their own — so the bound and the order live there,
    and a press is never queued behind scheduled work.

    The run is told to carry out the steps a person read rather than to
    work out its own — and the window it ran in is stamped on the row
    either side of it, because the edit journal and the action ledger are
    both append-only files in epoch seconds, so "what did this fix change"
    is answerable only as "what they recorded between these two instants"
    (`unfix.py`). The start goes to disk BEFORE the run, so a panel that
    dies mid-fix still leaves a window somebody can ask about.
    """
    job = JOBS.get(job_id, {})
    ts = int(job.get("finding_ts") or 0)
    finding = findings_store.get(ts)
    if finding is None:
        _set_job(job_id, state="error", error="that finding is gone")
        return
    if (finding.get("plan") or {}).get("ops"):
        # A plan written as typed operations: the panel carries out the
        # deterministic ones and the agentic one runs under its contract.
        await changes_area._run_typed_fix(job_id, finding)
        return
    try:
        # the route already claimed it on disk — this is the in-memory half
        _set_job(job_id, state="fixing", error="")
        memory = await asyncio.to_thread(_read_shared_memory)
        # The protected list rides in the prompt because this is the one
        # Claude path with a shell and a file editor, and neither of
        # those passes the MCP chokepoint the list is enforced at. Read
        # through `automation_writer.protected_patterns`, which is the
        # single reader of the option — a second parse would be a second
        # answer to "is this entity protected".
        prompt = fixer.build_prompt(
            finding, memory=memory,
            protected=automation_writer.protected_patterns(),
            plan=finding.get("plan") or {})
        started = time.time()
        await asyncio.to_thread(findings_store.set_fix_window, ts,
                                started, None)
        result = await _claude(
            engine.run_agent, prompt, fixer.FIX_SYSTEM, eff_model(),
            FIX_TIMEOUT_S, FIX_MAX_TURNS, "fix",
            job="fix_apply", schema=fixer.RESULT_SCHEMA,
            priority=run_queue.PRESS)
        # Counted here and stored, rather than on every fetch of the tab:
        # see `findings_store.set_fix_window`. This is also the last moment
        # at which the count is certainly about this run and nothing else.
        await asyncio.to_thread(_close_fix_window, ts, started, time.time())
        _record_usage(result, job_id)
        if not result["ok"]:
            raise RuntimeError(result["error"] or "the fix run failed")

        parsed = fixer.parse_result(result["text"], result.get("data"))
        if parsed["needs_you"]:
            status = "needs_you"
        elif parsed["ok"]:
            status = "fixed"
        else:
            status = "failed"
        findings_store.set_status(ts, status, result=fixer.result_text(parsed),
                                  changed=parsed["changed"])
        if status == "fixed":
            # The run's own reading of what it did is not the check that
            # filed the row: that check is asked again once the change has
            # had a moment to land, and a fault it still sees reopens the
            # row as having come back (`_verify_fix`).
            _spawn_fix_verification(ts)
        # A change to the house is durable knowledge about it — the next
        # analysis must not rediscover a problem brAIn itself resolved.
        if status == "fixed" and parsed["changed"]:
            subjects = resident_look_area._finding_subjects(finding)
            await _submit_memory(
                f"brAIn fixed this on {time.strftime('%Y-%m-%d')}: "
                f"{finding['text']} — {'; '.join(parsed['changed'])}",
                source="fix", subject=subjects[0] if subjects else "",
                subjects=subjects[1:], record=True,
                run_id=capture.run_id_from(result.get("meta") or {}))
        # Anything it noticed on the way in becomes its own finding rather
        # than an edit it was not asked to make — and goes through triage
        # like every other producer's, because "I saw this while I was in
        # there" is the most side-channel of all the side channels.
        also = findings_store.add_many(triage.gate(
            changes_area._also_found_rows(parsed["also_found"], finding)))
        if also:
            log.info("the fix run also filed %d finding(s) for triage",
                     len(also))
        _set_job(job_id, state="done", error="")
        log.info("finding %s → %s", ts, status)
    except Exception as exc:  # noqa: BLE001 — job errors surface in the UI
        log.warning("fix for finding %s failed: %s", ts, exc)
        # Close the window on the way out too. A run that timed out may
        # have edited a file before it died, and a window with no end is
        # a question nothing can answer afterwards — the row will say
        # `failed` rather than offering the Undo, but what the run touched
        # is still bounded on disk for `brain undo` and for a report.
        # Both best-effort, for `_run_plan`'s reason: a store write that
        # raises on the error path is what used to kill the worker.
        try:
            findings_store.set_fix_window(ts, None, time.time())
            findings_store.set_status(
                ts, "failed",
                result=f"The fix run did not complete: {str(exc)[:400]}")
        except Exception as store_exc:  # noqa: BLE001 — see above
            log.warning("could not record the failed fix on finding %s: %s",
                        ts, store_exc)
        _set_job(job_id, state="error", error=str(exc)[:500])


# How long after a fix the check that filed the row is asked again. Past
# `findings_store.FIX_SETTLE_S` on purpose: a row is only called back once
# the change has had its settling moment.
FIX_VERIFY_DELAY_S = 180
_FIX_VERIFICATIONS: set = set()


def _spawn_fix_verification(ts: int) -> None:
    """Ask the originating check again, later, without holding anything up.

    Kept in a set so the task is not collected mid-sleep (the loop holds
    only a weak reference to a task), and dropped from it when done.
    """
    async def later() -> None:
        try:
            await asyncio.sleep(FIX_VERIFY_DELAY_S)
            await _verify_fix(ts)
        except asyncio.CancelledError:
            # The panel is shutting down; the next scheduled pass of the
            # same check is the verification this one would have been.
            pass
        except Exception as exc:  # noqa: BLE001 — a verification, not the fix
            log.debug("could not verify the fix for %s: %s", ts, exc)
    try:
        task = asyncio.get_running_loop().create_task(later())
    except RuntimeError:
        return              # no loop: a caller outside the panel's own
    _FIX_VERIFICATIONS.add(task)
    task.add_done_callback(_FIX_VERIFICATIONS.discard)


async def _rerun_check(source: str) -> dict:
    """Run one house check over a fresh snapshot and apply what it says.

    The re-run half of `_verify_fix` and `_verify_chore`: only a house
    check's row has a rule to re-run, and only a check that RAN may
    answer — a snapshot key that would not fetch is "I could not look".
    The answer goes through `clear_resolved`, the door the scheduled pass
    and "Check again" use, so what it does with a still-reported row (a
    fix that did not hold, a chore that is not done) is one rule.
    """
    check_id = source[6:] if source.startswith("check:") else ""
    if (not check_id or checks.get_check(check_id) is None
            or checks.is_shadow(check_id)):
        return {"checked": False, "why": "not a house check's row"}
    if CHECKS_STATE["running"]:
        # That pass is about to answer the same question.
        return {"checked": False, "why": "a checks pass is running"}
    started = time.time()
    snapshot = await checks.snapshot.collect(
        started, look=source == old_statistics.SOURCE)
    result = checks.run_all(snapshot, started, only=[check_id])
    if check_id not in result["ran"]:
        return {"checked": False,
                "why": (result["skipped"].get(check_id)
                        or result["errors"].get(check_id)
                        or "it could not run")}
    keys = {findings_store.normalize(f["text"]) for f in result["findings"]}
    await asyncio.to_thread(findings_store.clear_resolved,
                            {checks.source_for(check_id)}, keys)
    return {"checked": True, "check": check_id, "keys": keys}


# How long after a chore from a check is ticked off before that check is
# asked again: past `todo_store.CHORE_SETTLE_S`, so a battery device has
# reported its new level before "still 0%" is believed.
CHORE_VERIFY_DELAY_S = todo_store.CHORE_SETTLE_S + 60
_CHORE_VERIFICATIONS: set = set()


def _spawn_chore_verification(item: dict) -> None:
    """Ask the check behind a finished chore again, later.

    `_spawn_fix_verification`'s arrangement. In memory only, on purpose:
    a restart loses it, and the next scheduled pass of the same check is
    the same verification — `findings_store.clear_resolved` reopens a
    chore it still reports whichever pass asks.
    """
    source = str(item.get("source") or "")
    if not source.startswith("check:") or not item.get("finding_key"):
        return

    async def later() -> None:
        try:
            await asyncio.sleep(CHORE_VERIFY_DELAY_S)
            await _verify_chore(int(item["id"]))
        except asyncio.CancelledError:
            # The panel is shutting down; the next scheduled pass of the
            # same check reopens the chore if it is still reported.
            pass
        except Exception as exc:  # noqa: BLE001 — a verification, not the chore
            log.debug("could not verify chore %s: %s", item.get("id"), exc)
    try:
        task = asyncio.get_running_loop().create_task(later())
    except RuntimeError:
        return
    _CHORE_VERIFICATIONS.add(task)
    task.add_done_callback(_CHORE_VERIFICATIONS.discard)


async def _verify_chore(item_id: int) -> dict:
    """Re-run the check behind a chore marked done; reopen it if the check
    still reports the problem (through `clear_resolved`)."""
    item = await asyncio.to_thread(todo_store.get, item_id)
    if item is None or item.get("status") != "done":
        return {"checked": False, "why": "the item moved on"}
    answer = await _rerun_check(str(item.get("source") or ""))
    if not answer["checked"]:
        return answer
    still = item.get("finding_key") in answer["keys"]
    if still:
        log.info("chore %s came back: %s still reports it after it was "
                 "marked done", item_id, answer["check"])
    return {"checked": True, "came_back": still}


async def _verify_fix(ts: int) -> dict:
    """Run the check that filed a row brAIn just fixed, and believe it.

    What makes `fixed` a claim about the house rather than about a run.
    Only a house check's row can be verified this way — a model's report
    has no rule to re-run — and only a check that RAN may answer: a
    snapshot key that would not fetch is "I could not look", which leaves
    the row exactly as the fix left it. The answer goes through
    `clear_resolved`, the same door the scheduled pass and "Check again"
    use, so the reopen (`findings_store._came_back`) and the answer's
    lapse are one rule with three callers rather than three rules.
    """
    finding = await asyncio.to_thread(findings_store.get, ts)
    if finding is None or finding.get("status") != "fixed":
        return {"checked": False, "why": "the row moved on"}
    answer = await _rerun_check(str(finding.get("source") or ""))
    if not answer["checked"]:
        return answer
    keys = answer["keys"]
    check_id = answer["check"]
    still = findings_store.normalize(finding.get("text", "")) in keys
    if still:
        log.info("finding %s came back: %s still reports it after the fix",
                 ts, check_id)
    return {"checked": True, "came_back": still}


async def h_finding_fix(request: web.Request) -> web.Response:
    """"Show me what you'd change." Queues the READ-ONLY plan run.

    This route used to send the tool-enabled run at the house on the
    press. It is kept at the same path rather than renamed because a panel
    served before this update is still open in somebody's browser, and its
    Fix button must not 404 — what changed is what the press *buys*, and
    an old panel pressing it gets the plan step exactly as a new one does,
    which is the safer of the two answers to give a browser we cannot see.
    """
    finding = checks_area._finding_or_404(request)
    if not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first")
    # What a conversation about this finding agreed to change, when the
    # press came from a `plan` resolution in the chat. It is the plan
    # run's brief and nothing more: the run is still read-only, what it
    # writes is still a plan on the card, and the change still waits for
    # Apply — which is the whole reason the chat offers this rather than
    # acting itself.
    body = await _json_body(request)
    change = " ".join(str(body.get("change") or "").split())[:PLAN_CHANGE_MAX]
    why = await _start_plan(finding, change)
    if why:
        raise web.HTTPConflict(text=why)
    return web.json_response(await asyncio.to_thread(findings_area._findings_payload))


async def _start_plan(finding: dict, change: str = "") -> str:
    """Queue the read-only plan run for a finding. "" when it was queued,
    else why not. One implementation for the card's Fix and Morph's.

    The in-memory job is the authority on "a run is going" — it is what
    actually knows. The stored status is the copy the browser renders, and
    any left behind by a dead process is reconciled at startup.
    """
    change = " ".join(str(change or "").split())[:PLAN_CHANGE_MAX]
    job_id = f"{PLAN_JOB_PREFIX}{finding['ts']}"
    if finding["status"] in ("planning", "fixing") or not schedule_area._enqueue(
            job_id, kind="plan", finding_ts=finding["ts"], change=change):
        return "already being looked at"
    await asyncio.to_thread(findings_store.set_status, finding["ts"],
                            "planning", result="")
    return ""


async def _start_apply(finding: dict) -> str:
    """Queue the one tool-enabled run on a planned finding. "" when queued,
    else why not — `h_finding_apply`'s two refusals, for Morph's Apply too:
    the plan is read off the row inside `_run_fix`, never off a request."""
    plan = finding.get("plan") or {}
    if finding["status"] != "planned" or not plan.get("can_fix"):
        return ("there is no plan on this finding to apply — press Fix it "
                "first, and read what it says it would change")
    job_id = f"{FIX_JOB_PREFIX}{finding['ts']}"
    if not schedule_area._enqueue(job_id, kind="fix", finding_ts=finding["ts"]):
        return "already being fixed"
    await asyncio.to_thread(findings_store.set_status, finding["ts"],
                            "fixing", result="")
    return ""


async def h_finding_apply(request: web.Request) -> web.Response:
    """"Yes, do exactly that." Queues the one tool-enabled run in the panel.

    The consent is this press and nothing else, so it is refused without
    a plan on the row and refused for a plan that said software should not
    make this change — the card offers no Apply in either case, and a
    route that trusted the card would be a rule held in one place out of
    two. The plan itself is read off the row inside `_run_fix`, never
    taken from the request: what the run carries out has to be what was on
    the screen that was pressed.
    """
    finding = checks_area._finding_or_404(request)
    if not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first")
    why = await _start_apply(finding)
    if why:
        raise web.HTTPConflict(text=why)
    return web.json_response(await asyncio.to_thread(findings_area._findings_payload))


async def h_finding_cancel(request: web.Request) -> web.Response:
    """"No, don't." The row goes back to open and KEEPS its plan.

    Keeping it is the whole of the decision: the plan cost a Claude run,
    and somebody who wants to read it again — or think about it and come
    back — should not pay for it twice. Nothing else changes: the finding
    is open, exactly as it was before the press, so every other ending is
    on the card again.
    """
    finding = checks_area._finding_or_404(request)
    if finding["status"] != "planned":
        raise web.HTTPConflict(text="there is no plan waiting on this one")

    def drop() -> dict:
        findings_store.set_status(finding["ts"], "open", result="")
        return findings_area._findings_payload()

    return web.json_response(await asyncio.to_thread(drop))


async def h_finding_unfix(request: web.Request) -> web.Response:
    """Put back what the fix changed, and say what it could not.

    Deliberately NOT the toast's `undo_store` token: that ring is five
    minutes long and in memory, which is right for "I misclicked" on a row
    and wrong for bytes in `/config` and an automation Core has reloaded.
    This is a button on the card for as long as the row says `fixed`,
    because the thing it reverses is durable — see `unfix.py` for why the
    files come back and the service calls only get listed.

    Four steps in this order, which are four different claims: the files
    are restored, the domains they belong to are reloaded, the row goes
    back to `open` carrying what happened, and the calls are reported. A
    reload that Core refuses does not fail the undo — the bytes are
    already back, and a failure there is a sentence on the card rather
    than a reason to leave the file reverted while the row says otherwise.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    finding = checks_area._finding_or_404(request)
    if finding["status"] != "fixed":
        raise web.HTTPConflict(
            text="there is nothing to undo: brAIn has not changed anything "
                 "for this finding")
    started = float(finding.get("fix_started") or 0)
    ended = float(finding.get("fix_ended") or 0)
    if started <= 0 or ended <= 0:
        # A fix from before the window was recorded — an add-on updated
        # while a fixed row sat on the tab. "I could not tell what this
        # changed" and "it changed nothing" are different claims, and
        # answering with the second would put the row back to open while
        # the change stands. The card hides the button for the same
        # reason; this is the half that cannot be hidden from.
        raise web.HTTPConflict(
            text="brAIn did not record what this fix changed — it ran "
                 "before the panel kept that window. `brain undo` in the "
                 "terminal lists every file Claude has edited.")

    # A typed fix's own edits are the panel's journal lines, named by the
    # intervention it recorded — the one Undo reverses both halves.
    applied = await asyncio.to_thread(interventions.for_finding,
                                      int(finding["ts"]))
    entries = await asyncio.to_thread(
        unfix.journal_entries, started, ended,
        (applied or {}).get("journal_ts") or ())
    calls = await asyncio.to_thread(unfix.service_calls, started, ended)
    outcome = await asyncio.to_thread(unfix.revert_edits, entries, ended)
    back = outcome["restored"] + outcome["removed"]
    if outcome["failed"] and not back and not (applied or {}).get("undo"):
        # Nothing went back, so the fix still stands and the card says so.
        raise web.HTTPConflict(text="brAIn put nothing back: " + "; ".join(
            f"{os.path.basename(path)}: {why}"
            for path, why in outcome["failed"])[:600])
    registry_failures = await changes_area._undo_intervention(finding) if applied else []

    reload_failures = []
    for domain, service in outcome["reloads"]:
        try:
            await ha_data.call_core_service(domain, service)
        except Exception as exc:  # noqa: BLE001 — the bytes are already back
            reload_failures.append(
                f"{domain} would not reload, so Home Assistant is still "
                f"running what the fix wrote until it does: {exc}")
            log.warning("could not reload %s after an undo: %s", domain, exc)

    text = "\n\n".join([unfix.summary(outcome, calls)] + reload_failures
                       + [f"Could not put a registry change back: {why}"
                          for why in registry_failures])

    def restore() -> dict:
        findings_store.set_status(finding["ts"], "open", result=text,
                                  changed=[])
        return findings_area._findings_payload()

    payload = await asyncio.to_thread(restore)
    await asyncio.to_thread(outcomes.note_undone, finding["ts"],
                            finding.get("text") or "")
    # The fix queued "brAIn fixed this on …" when it finished, and that is
    # no longer true. A correction is the one thing that is right whether
    # or not the consolidator has got to it yet: still in the queue, the
    # two lines are reconciled in the same pass; already in the document,
    # this is the only honest way to say otherwise — which is the door the
    # memory inbox exists to be. Nothing is written when the fix recorded
    # no change, because there is no claim to correct.
    if finding.get("changed"):
        await _submit_memory(
            f"brAIn undid its own fix on {time.strftime('%Y-%m-%d')}: "
            f"{finding['text']} — the change was put back"
            + (", except for what had been changed since."
               if outcome["failed"] else
               ", so the house is as it was before it."),
            source="fix", record=True)
    log.info("finding %s undone: %d file(s) back, %d service call(s) listed",
             finding["ts"],
             len(outcome["restored"]) + len(outcome["removed"]), len(calls))
    return web.json_response(payload)


def routes(app: web.Application) -> None:
    app.router.add_post("/api/finding/{ts}/fix", h_finding_fix)
    # The three halves of the plan-first fix. Before the {verb} catch-all
    # for snooze's reason: none of them is an ending, so none may fall
    # into the table of them.
    app.router.add_post("/api/finding/{ts}/apply", h_finding_apply)
    app.router.add_post("/api/finding/{ts}/cancel", h_finding_cancel)
    app.router.add_post("/api/finding/{ts}/unfix", h_finding_unfix)
