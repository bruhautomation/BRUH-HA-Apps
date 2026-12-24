"""The panel's own long-lived loops: starting them, their heartbeats, and the card worker."""
from __future__ import annotations

import asyncio
import functools
import logging
import time

import journal

import areas.card_mirror as card_mirror_area
import areas.card_runs as card_runs_area
import areas.doctor_runs as doctor_runs_area
import areas.fixes as fixes_area
import areas.jobs as jobs_area
import areas.learning as learning_area
from areas.options import FIX_TIMEOUT_S, PLAN_TIMEOUT_S, eff_timeout_s
from areas.common import LOOPS, _beat
from areas.jobs import (
    DELETED_RUNS, FINISHED_STATES, JOBS, _prune_jobs, _set_job,
)

log = logging.getLogger("brain")

# The job the generation worker is on, and since when. An idle worker
# blocks on its queue for hours and that is health; one on the same job for
# hours longer than any run is allowed is a worker that is stuck.
WORKER_STATE: dict = {"job": None, "since": 0.0}


def _supervise(name: str, coro, stall_after_s: float | None = None):
    """Start one long-lived loop, and find out if it ever stops."""
    now = time.time()
    task = asyncio.create_task(coro)
    LOOPS[name] = {"started_at": now, "beat_at": now, "alive": True,
                   "stall_after_s": stall_after_s, "error": "",
                   "task": task}
    task.add_done_callback(functools.partial(_loop_ended, name))
    return task


def _loop_ended(name: str, task: asyncio.Task) -> None:
    """A supervised loop finished. Cancelled is a shutdown; anything else is
    a loop that is never coming back, and it is said at warning with its
    reason rather than left to an unretrieved-exception line."""
    row = LOOPS.get(name)
    if row is None or row.get("task") is not task:
        # A loop from an earlier app ending after a new one took its name.
        return
    row["alive"] = False
    row["ended_at"] = time.time()
    if task.cancelled():
        row["stopped"] = True
        return
    exc = task.exception()
    if exc is not None:
        row["error"] = f"{type(exc).__name__}: {exc}"[:300]
        log.warning("the %s loop died: %s", name, row["error"],
                    exc_info=(type(exc), exc, exc.__traceback__))
    else:
        row["error"] = "it returned, and it is meant to run for ever"
        log.warning("the %s loop stopped: %s", name, row["error"])


# What one pass of a loop may take before "it has not gone round" means it
# is hung: the longest passes run Claude turns behind the run queue (a
# look and three investigations, a brief, a weekly report).
LOOP_PASS_S = 2 * 3600
# How long the app's cleanup waits for its cancelled loops to finish.
LOOP_STOP_WAIT_S = 5.0
# How often a loop that has not ended yet is cancelled again.
LOOP_RECANCEL_S = 0.2


def _stall_after(first_delay_s: float, poll_s: float) -> float:
    """How long a beating loop may go without one before health says it is
    stuck: its first wait, three of its own ticks, and a pass's length."""
    return float(first_delay_s) + 3 * float(poll_s) + LOOP_PASS_S


def _worker_busy_limit_s() -> float:
    """Longer than any job the worker runs may legitimately take.

    A card is a search and then possibly a snapshot, each on the
    generation timeout; a fix is its own timeout and its plan before it.
    Twice the longest of those, plus room for the checks around them, is
    a job that is not coming back.
    """
    try:
        gen = float(eff_timeout_s())
    except Exception:  # noqa: BLE001 — a diagnostics read, not a run
        gen = 480.0
    return 2 * max(2 * gen, FIX_TIMEOUT_S + PLAN_TIMEOUT_S) + 600


def _loop_health(now: float | None = None) -> dict:
    """Every supervised loop: alive or not, when it last went round, and
    (for the worker) what it is on. The numbers `health.problems` reads."""
    now = time.time() if now is None else now
    out: dict = {}
    for name, row in list(LOOPS.items()):
        task = row.get("task")
        if task is not None and task.get_loop().is_closed():
            # A loop from an app whose event loop has gone — a test, the
            # demo panel's first boot — says nothing about this one.
            continue
        entry = {
            "alive": bool(row.get("alive")),
            "stopped": bool(row.get("stopped")),
            "error": journal.scrub(row.get("error") or ""),
            "beat_age_s": int(now - float(row.get("beat_at") or now)),
            "stall_after_s": row.get("stall_after_s"),
        }
        if name == "worker":
            since = float(WORKER_STATE.get("since") or 0)
            entry["busy_s"] = int(now - since) if since else 0
            entry["busy_limit_s"] = int(_worker_busy_limit_s())
            entry["queued"] = jobs_area.QUEUE.qsize()
        out[name] = entry
    return out


async def _dispatch(job_id: str) -> None:
    kind = JOBS.get(job_id, {}).get("kind")
    if kind == "fix":
        await fixes_area._run_fix(job_id)
    elif kind == "plan":
        await fixes_area._run_plan(job_id)
    elif kind == "milestone":
        await learning_area._run_milestone(job_id)
    elif kind == "doctor":
        await doctor_runs_area._run_doctor_deep(job_id)
    elif kind == "rehearse":
        await doctor_runs_area._run_rehearsal(job_id)
    elif kind == "sweep":
        await doctor_runs_area._run_sweep(job_id)
    else:
        await card_runs_area._generate(job_id)


def _cancel_requested() -> bool:
    """Whether the running task has been asked to stop, whatever arrived.

    A cancel does not always arrive as `CancelledError`. `asyncio.gather`
    sets its outer future from the first child to finish, so a child that
    had already failed — a DNS lookup that came back "not known" in the
    same pass of the loop — turns a cancel of the task awaiting it into
    that child's exception, and a handler's `except Exception` then
    swallows the shutdown as an ordinary failed job. `Task.cancelling()`
    still counts the request, which is what this reads.
    """
    task = asyncio.current_task()
    return bool(task is not None and task.cancelling())


async def _worker() -> None:
    """The generation queue's one consumer, which must outlive its jobs.

    It had no `except`, so a handler that raised past its own error state
    ended the loop — and `_run_fix` and `_run_plan` write the findings
    store from inside their except blocks, where `atomic_write` re-raises
    an OSError: a full or read-only /data during one failed fix killed the
    worker for good, and cards, fixes and plans then queued for ever while
    `/api/status` said "queued" and health said ok. Now a handler that
    raises costs its own job and nothing else: the job is marked errored
    with the reason, the log says so at warning, and the next job runs.
    """
    # Before the first card this start makes, and off the start's own gate.
    await asyncio.to_thread(card_mirror_area._rewrite_card_mirrors)
    while True:
        job_id = await jobs_area.QUEUE.get()
        WORKER_STATE.update(job=job_id, since=time.time())
        _beat("worker")
        try:
            if JOBS.get(job_id, {}).get("state") in (None, *FINISHED_STATES):
                continue  # deleted while it waited
            await _dispatch(job_id)
            # A cancel that reached the job as some other exception (see
            # `_cancel_requested`) is still a cancel: honoured here rather
            # than going back to `QUEUE.get()` with nothing left to end it.
            if _cancel_requested():
                raise asyncio.CancelledError
        except Exception as exc:  # noqa: BLE001 — one job, never the worker
            log.warning("the %s job %s failed outside its own handling: %s",
                        JOBS.get(job_id, {}).get("kind") or "insight",
                        job_id, exc, exc_info=True)
            try:
                _set_job(job_id, state="error",
                         error=f"brAIn could not finish this: {exc}"[:500])
            except Exception:  # noqa: BLE001 — bookkeeping on the way out
                log.debug("could not mark %s errored", job_id, exc_info=True)
        finally:
            jobs_area.QUEUE.task_done()
            DELETED_RUNS.discard(job_id)
            WORKER_STATE.update(job=None, since=0.0)
            _beat("worker")
            # `_set_job` sweeps every ordinary ending; this covers the one
            # that is not ordinary — a handler that raised past its own
            # error state — so nothing can leave a row behind by failing in
            # a way nobody wrote down.
            try:
                _prune_jobs()
            except Exception:  # noqa: BLE001 — a prune is housekeeping
                log.debug("could not prune finished jobs", exc_info=True)
