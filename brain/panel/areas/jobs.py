"""The job table, the work queue and the state of what is running."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

from aiohttp import web

import baselines
import eventbus
import journal
import model_plan
import resident
import run_queue
import triage
import usage_store

from areas.options import INSIGHTS_DIR, eff_model

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Job state
# ---------------------------------------------------------------------------
# JOBS[insight_id] = {state, phase, started_at, error, question}
JOBS: dict[str, dict] = {}
QUEUE: asyncio.Queue[str] = asyncio.Queue()


def _rebind_queue() -> None:
    """Give the running loop its own work queue, carrying anything waiting.

    An `asyncio.Queue` binds to the loop that first awaits it, and this
    one is a module global — so a process that builds a second app in a
    second loop hands its worker a queue it can never read from. Called
    once from `on_startup`, where the loop is the app's own.

    Whatever was already queued is carried across rather than dropped:
    in the add-on there is never anything (nothing enqueues before the
    app is up), and losing a job to a tidy-up would be the wrong way for
    a housekeeping call to be wrong.
    """
    global QUEUE
    waiting = []
    while True:
        try:
            waiting.append(QUEUE.get_nowait())
        except asyncio.QueueEmpty:
            break
    QUEUE = asyncio.Queue()
    for job_id in waiting:
        QUEUE.put_nowait(job_id)


def _rebind_resident_queue() -> None:
    """`_rebind_queue`'s rule, one queue over.

    An `asyncio.Queue` belongs to whichever loop first touches it, and this
    one is a module global that a producer may have filled before any loop
    ran. In the add-on that is one loop and the distinction never arises;
    anywhere that builds a second app (a test, the demo panel) the first
    `get_nowait` raises "bound to a different event loop" into a task
    nobody awaits. Rebinding costs one object and keeps what was queued.
    """
    global RESIDENT_QUEUE
    waiting = []
    while True:
        try:
            waiting.append(RESIDENT_QUEUE.get_nowait())
        except asyncio.QueueEmpty:
            break
    RESIDENT_QUEUE = asyncio.Queue()
    for signal in waiting:
        RESIDENT_QUEUE.put_nowait(signal)


# The house checks (panel/checks): whether a pass is in flight, and the
# summary of the last one — which is what /api/checks, `brain check list`
# and the diagnostics bundle read.
CHECKS_STATE: dict = {"running": False, "last": None}
# The first look's per-day runaway guard. A dict for `CHECKS_STATE`'s
# reason rather than module-level counters rebound through `global`.
# `day`/`runs` count looks against `triage.MAX_PER_DAY`:
# counted per local day and reset with it. In memory on purpose — it is a
# guard against a loop and not a budget, and a restart that forgets it
# costs at most one more day's worth of runs, where a guard that survived
# a restart would need a store nothing else reads.
TRIAGE_STATE: dict = {"day": "", "runs": 0}


def _seconds_left_today(now: float) -> float:
    """Seconds from ``now`` to the next local midnight — the day
    `_triage_runs_today` counts in."""
    local = time.localtime(now)
    midnight = time.mktime((local.tm_year, local.tm_mon, local.tm_mday + 1,
                            0, 0, 0, 0, 0, -1))
    return max(0.0, midnight - now)


def _triage_runs_today(now: float) -> int:
    """How many triage runs this local day has spent, rolling the day."""
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    if TRIAGE_STATE.get("day") != day:
        TRIAGE_STATE["day"] = day
        TRIAGE_STATE["runs"] = 0
    return int(TRIAGE_STATE.get("runs") or 0)


# ---------------------------------------------------------------------------
# The Resident — the attention loop
# ---------------------------------------------------------------------------
#
# Everything else scheduled in this file is a rule that decides what a
# household is told. This is the inversion the 2.0 plan is written for: the
# rules become senses, a cheap look decides what is worth anybody's
# attention, and only what survives that buys a stronger run. Three pieces
# live here and none of them judges anything — `signals` shapes what
# happened, `resident` holds the prompts and the budget, `cases` is what a
# person reads.
#
# The queue is the HAND-OFF and the pending list is the batch being built.
# `eventbus` calls `_resident_offer` from inside a socket pump, where
# anything that blocks blocks the read, so the producer side is one
# `put_nowait` and nothing else; the cap, the dedupe and the ranking all
# happen on the tick, off that path.
RESIDENT_STATE: dict = {
    "running": False,        # a look or an investigation is in flight
    "last_look_at": 0.0,
    "last_investigation_at": 0.0,
    "last_sweep_at": 0.0,      # when the findings queue was last read
    "queue_len": 0,          # signals waiting to be looked at
    "waiting": 0,            # what did not fit the last batch
    "hot_pending": 0,        # …of which are hot, and so are not left waiting
    "investigations_waiting": 0,
    "dropped": 0,            # signals the cap took, counted rather than quiet
    "duplicates": 0,         # cases the store already held
    # Events with nothing in them to judge (`signals.SETTLED_KINDS`), counted
    # by kind, logged and never queued.
    "settled": {},
    "resolved": 0,           # filed rows looked into and set aside, unasked
    "stood_down": 0,         # cases set aside on brAIn's own record
    "last_error": "",
    # Since when the looks themselves have been held by an allowance (the
    # ledger's, or the day's count), or 0 while they run. A gate a person
    # chose (paused, the usage budget) is not this: that is a refusal, not
    # a fault. `health` turns a long hold into a sentence.
    "held_since": 0.0,
    # Why the looks, and the investigations, are running below the tier the
    # dial or a typed model put them on (that allowance is spent), or ""
    # while they are not.
    "looks_stepped_down": "",
    "investigations_stepped_down": "",
    # What left the pending list without a look, by why: `stale` (a day
    # old), `resolved` (a filed row settled while it waited), `cap` (the
    # cap took it), and the kinds `_settled_moves` lets go. `dropped` is the
    # sum, kept for the screens that read it.
    "dropped_why": {},
    # A look that ran out of time (`resident.TIMEOUT_S`) answers nothing:
    # its whole batch goes back on the pending list, and this is how many
    # it handed back unreviewed — 0 once a look comes back. `timeouts` is
    # how many looks in a row ran out, and `batch_limit` the smaller batch
    # the next look takes after one ran out on a nearly full batch (0 is
    # `resident.MAX_BATCH`); each look that comes back grows it again.
    "left_unreviewed": 0,
    "timeouts": 0,
    "batch_limit": 0,
}
# A row from a rule three Wrongs deep waits for its look (`triage.
# waiting_too_long`); this is how the store knows whether one has run.
triage.LAST_LOOK_AT = lambda: RESIDENT_STATE.get("last_look_at")
# What producers hand signals to. A module global bound to whichever loop
# touches it first, so it is rebound at startup beside `QUEUE` for the same
# reason: a second app (a test, the demo panel) would otherwise get
# "bound to a different event loop" out of a task nobody awaits.
RESIDENT_QUEUE: asyncio.Queue = asyncio.Queue()
# The batch being built. Separate from the queue because the cap is applied
# by salience, which needs the whole set in one place — and because the
# queue's own `get()` would block the tick on an empty house.
RESIDENT_PENDING: list[dict] = []
# The finding ids inside the batch a look is judging right now. A producer
# that files while a look is in flight would otherwise offer a row that is
# already being judged — harmless (`record_triage` only touches a row still
# in `triaging`) and still a wasted line of a batch.
RESIDENT_INFLIGHT: set[int] = set()
# Filed rows a first look has JUDGED and sent to be looked into, while that
# investigation runs (`_resident_apply`'s `looked_into`). Such a row stays
# `triaging` on purpose — it is shown when the investigation decides — but
# it is no longer waiting for a look, and `_waiting_rows` counted it as one
# for as long as the investigations took, in run-queue time. In memory, as
# the tick that fills it is: a restart leaves the row `triaging`, and the
# next look judges it again, which is the honest answer to a run that died.
RESIDENT_LOOKED_INTO: set[int] = set()
# Investigations a look decided on that the ledger could not pay for yet,
# with the look's reason. Parked here rather than put back on the pending
# list: back there they were re-judged by a fresh paid look every minute
# while hot, with no memory of the verdict, and a hot one could spend the
# day's whole look allowance asking the same question while Haiku went on
# answering it the same way. The next allowance drains this with no new
# look; capped, oldest dropped and counted.
RESIDENT_PARKED: list[tuple[dict, str, int]] = []
RESIDENT_PARKED_MAX = 50
# The budget, per local day, per tier. On disk: a restart is the first thing
# anybody does after changing an option, and an in-memory count makes
# "twice a day" mean "twice per restart".
#
# The day is the HOUSE's: the reader is handed over rather than a zone,
# because this is built at import and a zone read then is UTC for the life
# of the process — the midnight-UTC day the class exists not to keep.
LEDGER = resident.Ledger(tz=lambda: baselines.house_timezone()[0])


def _resident_tier(job: str, thinking: str) -> str:
    """The tier a Resident run of `job` is about to be charged to.

    The plan as the dial and a typed model actually move it, never the
    table's tier: `resident.tier_for` answers what a job is PLANNED at,
    and a ledger asked about that let `generous` run investigations on
    Opus against the Sonnet allowance, and a typed Opus run first looks
    on Opus against nothing at all.
    """
    return model_plan.run_tier(job, thinking, eff_model())


def _look_charge(thinking: str) -> tuple[str, str]:
    """`(tier a look runs on, tier its run is charged to)`.

    A look the OWNER's model option promoted is charged to the tier the
    dial planned it on — the cheap one, which no counter stops.
    Charged where it ran, a Sonnet option spent the investigations'
    allowance on looks every ten minutes and parked them by the small
    hours. It still steps down as `resident.look_tier` says once the
    investigations have spent their half, so it is never stopped either.
    Sonnet only: a typed Opus stays bounded by its own allowance."""
    wanted = _resident_tier(resident.JOB_FIRST_LOOK, thinking)
    planned = model_plan.run_tier(resident.JOB_FIRST_LOOK, thinking)
    if (wanted != planned and wanted == "sonnet"
            and resident.Ledger.cap(planned, thinking) is None):
        return wanted, planned
    return wanted, wanted


def _model_for(job: str, tier: str) -> tuple[str, dict]:
    """`(model, extra arguments)` for a run of ``job``: the plan's own when
    ``tier`` is "", else that tier's alias with the effort the table plans
    for the job, for a run that goes on below the tier chosen for it."""
    if not tier:
        return eff_model(), {}
    return tier, {"effort": model_plan.resolve(
        job, model_plan.DEFAULT_THINKING, "")[1]}


def _note_step_down(key: str, what: str, tier: str, why: str) -> None:
    """Say once, in the log and the diagnostics, that ``what`` goes on below
    the model chosen for it, and take it back once that is over."""
    if why != RESIDENT_STATE.get(key, ""):
        if why:
            log.info("%s go on at the %s tier: %s", what, tier, why)
        RESIDENT_STATE[key] = why


def _ran_tier(result: dict, job: str) -> str:
    """The tier a finished run RAN on, read off the model the engine sent."""
    sent = (result.get("meta") or {}).get("model") if isinstance(result, dict) else ""
    return model_plan.tier_of(sent or "") or resident.tier_for(job)
# The subscription. Built in `on_startup`, because it needs a loop.
EVENT_BUS: eventbus.EventBus | None = None

# How often a look happens with nothing hot in the queue. Ten minutes is
# the plan's suggested floor and the one number worth measuring on real
# houses before it becomes a default, so it is an env var rather than an
# option: nothing on the Configuration tab should ask somebody to choose it.
RESIDENT_LOOK_S = max(60, int(os.environ.get("BRAIN_RESIDENT_LOOK_S", "600")))
# …and the floor a HOT signal may cut it to. Hot means "look now rather
# than on the timer", which is the one thing a signal is allowed to cause
# by itself — so a house producing hot signals in a burst still looks once
# a minute rather than once per leak sensor.
MIN_LOOK_SPACING_S = 60
# How often the loop wakes to ask. Short, because the whole point of a hot
# signal is that it does not wait out the interval; a tick with an empty
# queue is one `qsize()` and a comparison.
RESIDENT_TICK_S = 5
# …and how often that tick READS THE STORE. The queue of rows nothing has
# looked at, and the sweep for ones left past the hour, are two full loads
# of the findings file, and doing them twelve times a minute on a Pi with
# an SD card under it is the cost this loop's short tick was not meant to
# buy. A minute is far inside `triage.STALE_S` and far inside the look's
# own interval; what the five-second tick is FOR is a hot signal off the
# event bus, and that arrives on the queue rather than through a file.
RESIDENT_SWEEP_S = 60
# The first tick waits for the panel to settle, `_checks_loop`'s rule: the
# startup sequence is already racing the recorder, and the queue is empty
# until something has produced a signal anyway.
RESIDENT_FIRST_DELAY_S = 90
# How many signals may wait. Past it the cap drops the least salient
# non-hot one — the oldest of those where several tie — and counts it,
# because a queue that silently discards is one nobody can trust.
RESIDENT_QUEUE_MAX = 500
# The job a case the first investigation was unsure about is re-run under.
# A JOB name and never a tier, because `model_plan` owns which tier a job
# costs and `resident.tier_for` is how the budget asks — a second answer to
# that written here is the release where the attention loop quietly reaches
# the top tier.
ESCALATE_JOB = "synthesis"
# How many investigations one look may start. Each is a Sonnet run with
# tools, so this is the runaway guard and the ledger is the budget; the
# surplus stays queued and says so rather than being dropped.
MAX_INVESTIGATIONS_PER_LOOK = 3
# How long a signal may wait in the pending list before it is dropped as a
# fact about a house that has moved on. A day: the look runs every ten
# minutes, so anything still here is something a gate held, and a week-old
# door opening is not evidence about this afternoon.
RESIDENT_SIGNAL_TTL_S = 86400
# Safety sensors the bus has seen TRIP, and when. The device class lives on
# the event's own attributes and a signal deliberately carries neither a
# class nor a verdict, so this is where the one fact the `act` verdict needs
# is kept — recorded at the moment the bus admitted the event, never
# re-fetched, because a fetch inside the attention loop is the thing this
# whole design is trying to stop doing. Bounded and pruned: it is an index
# of what is tripped now, not a history.
SAFETY_SUBJECTS: dict[str, float] = {}
SAFETY_SUBJECT_TTL_S = 6 * 3600
# The producer every safety case files under, whoever filed it — the lane
# or a Resident `act`. Its own source rather than `resident` so the
# notifier can give it `now` (`notify_router.PRODUCER_URGENCY`) and so
# "Stop raising these" can be refused for it by name: a mute on the rule
# that reports leaks is not a thing this panel offers.
SAFETY_SOURCE = "safety"
MAX_SAFETY_SUBJECTS = 200
# Doors, windows and locks the bus has seen change, and when — the index
# `camera_policy.trip_kind` reads to decide whether an investigation may
# use a camera. Filled by the same raw hook, for the same reason: the
# device class lives on the event's attributes and a signal carries none.
CLOSURE_SUBJECTS: dict[str, float] = {}
CLOSURE_SUBJECT_TTL_S = 86400
MAX_CLOSURE_SUBJECTS = 200


CHECKS_FIRST_DELAY_S = 120
CHECKS_TICK_S = 300
# How far back a replay reaches by default. A month is what the recorder
# keeps on a default install, so asking for more usually answers with a
# shorter window and no way to tell; `shadow.MAX_WINDOW_DAYS` is the
# ceiling somebody may ask for by hand.
REPLAY_DAYS = 30
# The diagnostics mirror, for the integration's Download-diagnostics button.
# /data is invisible to Home Assistant, so the panel publishes to the shared
# volume — same reasoning as the findings mirror, same skip rule for a dev
# checkout whose /config does not exist.
DIAGNOSTICS_FILE = Path(os.environ.get(
    "BRAIN_DIAGNOSTICS_FILE", "/config/.brain/diagnostics.json"))
DIAGNOSTICS_PUBLISH_S = 3600
DIAG_STATE: dict = {"published_at": 0.0}

# Which version of the brAIn integration Home Assistant is RUNNING, beside
# the one run.sh deployed. run.sh copies new integration files into
# /config/custom_components at every start, and Home Assistant goes on
# running the old code until it restarts — so the add-on and the
# integration can be a version apart for days, and the only thing that
# said so was a Repairs entry. The integration writes what it loaded
# (`integration_loaded.json`, at setup: version and code fingerprint),
# run.sh writes the marker only when the code it deployed differs from the
# code loaded (an update that moved only the version owes no restart), and
# the panel reads both for the fault list.
INTEGRATION_LOADED_FILE = Path(os.environ.get(
    "BRAIN_INTEGRATION_LOADED_FILE", "/config/.brain/integration_loaded.json"))
RESTART_MARKER_FILE = Path(os.environ.get(
    "BRAIN_RESTART_MARKER_FILE", "/config/.brain/restart_required"))


def _integration_versions() -> dict:
    """`{loaded, required, restart_pending}` — what Home Assistant is
    running, what the add-on deployed and is waiting on, and whether a
    restart is owed. Never raises; a file that cannot be read is a None."""
    def _read(path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    loaded = _read(INTEGRATION_LOADED_FILE) or {}
    marker = _read(RESTART_MARKER_FILE)
    loaded_v = str(loaded.get("version") or "") or None
    required = str((marker or {}).get("required_version") or "") or None
    # By the code's fingerprint when both sides carry one (the version moves
    # with every release, the code does not), else by version.
    wanted_fp = str((marker or {}).get("fingerprint") or "")
    loaded_fp = str(loaded.get("fingerprint") or "")
    if marker is not None and wanted_fp and loaded_fp:
        pending = wanted_fp != loaded_fp
    else:
        pending = marker is not None and (
            not required or not loaded_v or required != loaded_v)
    return {"loaded": loaded_v, "required": required,
            "restart_pending": bool(pending)}


def _journal_usage_listener(row: dict) -> None:
    """A finished run tells the usage tracker to ask again.

    Hooked on the journal for the same reason the report writer is: every
    Claude run of every kind already records itself here, so voice, the
    chat, a card, a fix, study and the consolidator are covered by having
    done so rather than by six callers remembering to.

    The account's figure moves when a run spends tokens and at no other
    time, so this is the moment one request is worth making — and it is
    also the only moment the credential is certainly usable, because the
    CLI mints the next access token from the refresh token as part of a
    run and nothing else on the box can. A checks pass or a baseline build
    with no model behind it is not a nudge (`journal.is_claude_run`), and
    the tracker spaces the requests out itself: this says what happened,
    not how often to ask.

    Synchronous on purpose — it is one `open` and a close, where the
    report writer's five-second log fetch is what needed a thread.
    """
    if journal.is_claude_run(row):
        usage_store.nudge()


_CLI_VERSION: dict = {"value": None}
AUTH_CHECK: dict = {"state": "unchecked", "error": "", "checked_at": 0,
                    "running": False, "limited": ""}
# How often the credential was changed from here (a token saved, a guided
# sign-in finished, a sign-out), and whether a guided sign-in is still to be
# checked. A check answers for the credential it started with, so one that
# ends after a change is dropped and asked again.
AUTH_CHANGES: dict = {"count": 0, "setup_pending": False}
# How old a settled auth verdict may get before it is re-earned.
#
# The check used to run at startup, after a credential was saved, and after
# the guided sign-in — and never again. So a credential that died on a
# Tuesday afternoon was reported by nothing: /api/status went on serving
# `state: "ok"` from a check made days earlier, the chip stayed hidden
# because a working login is not news, and the first real symptom was voice
# and automations failing while the terminal carried on working off a
# different store. A verdict nothing re-earns is the same failure the usage
# tracker had — a reading nothing can correct.
#
# It is re-earned lazily off /api/status rather than on a timer, because
# `validate_auth` is a real `claude -p` call and an unattended timer would
# spend account tokens forever on a question nobody is asking. The panel
# polls status while it is open, so the check costs one tiny turn per
# interval while somebody is looking and nothing at all when they are not.
# Six hours because a credential dies on the scale of hours, not minutes.
#
# A *failed* verdict ages out too: somebody who fixes their login in the
# terminal should not have to restart the add-on for the panel to notice.
AUTH_RECHECK_S = int(os.environ.get("BRAIN_AUTH_RECHECK_S", 6 * 3600))
AUTH_UNREACHABLE_RECHECK_S = 10 * 60
# The words a sign-in check that never reached Claude ends with: DNS, a
# refused or reset connection, no route. Not the credential's answer.
_NETWORK_RE = re.compile(
    r"ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENETUNREACH|"
    r"EHOSTUNREACH|getaddrinfo|fetch failed|network error|socket hang up|"
    r"connection (?:error|refused|reset)|unable to connect|could not resolve",
    re.IGNORECASE)


# "searching" is most of a card run (`_search_run`): left out, a due card was
# queued again on every scheduler tick of its own run and made twice.
ACTIVE_STATES = ("queued", "collecting", "searching", "generating", "parsing",
                 "planning", "fixing")


# A job that has ENDED, as opposed to one that is merely not in
# `ACTIVE_STATES`: a run in flight must never be prunable because of a word
# that list has not been told about. What is swept is what said it was
# finished.
FINISHED_STATES = ("done", "error")

# The ledger is unbounded by construction: `JOBS[id]` is written for every
# card, every `fix:{ts}`, every `plan:{ts}`, every milestone and every deep
# check, and only a card's own id is ever reused. A card job is keyed on the
# card, so there are as many of those as there are cards; a fix or a plan is
# keyed on a finding's TIMESTAMP, so a house that settles a few findings a
# day grows this dict for ever and the only thing that empties it is a
# restart. Two bounds, because they answer different failures: the age is
# what keeps a long-running panel's ledger to the jobs somebody might still
# be looking at, and the cap is what stops a burst outrunning the age.
JOB_TTL_S = float(os.environ.get("BRAIN_JOB_TTL_S", 6 * 3600))
MAX_JOBS = int(os.environ.get("BRAIN_MAX_JOBS", 200))


def _job_active(job_id: str) -> bool:
    return JOBS.get(job_id, {}).get("state") in ACTIVE_STATES


def _prune_jobs(now: float | None = None) -> int:
    """Forget finished jobs. Returns how many were dropped.

    **A running job is never taken**, whatever the cap says: the record is
    how `/api/status` reports a spinner and how the worker finds its own
    `kind`, so evicting one live would be a card that generates into
    nothing. The cap therefore bounds what has FINISHED, and a panel with
    200 jobs in flight is a panel with a different problem.

    Oldest first, by the `updated_at` `_set_job` already stamps, so what
    goes is what nobody has looked at for longest.
    """
    now = time.time() if now is None else now
    finished = sorted(
        (float(job.get("updated_at") or 0), job_id)
        for job_id, job in JOBS.items()
        if job.get("state") in FINISHED_STATES)
    drop = [job_id for stamp, job_id in finished if now - stamp >= JOB_TTL_S]
    over = len(JOBS) - len(drop) - MAX_JOBS
    if over > 0:
        drop += [job_id for _stamp, job_id in finished
                 if job_id not in drop][:over]
    for job_id in drop:
        JOBS.pop(job_id, None)
    return len(drop)


# Cards deleted while their run was going. A run cannot be called back, so
# what it still writes, its state here and then the card itself, is dropped
# until the worker is done with it: the card came back with its answer.
DELETED_RUNS: set[str] = set()


def _forget_job(card_id: str) -> None:
    """A deleted card's job. Called on the loop before anything of the card
    is erased, so its run cannot land in between."""
    state = (JOBS.pop(card_id, None) or {}).get("state")
    if state not in (None, "queued", *FINISHED_STATES):
        DELETED_RUNS.add(card_id)


def _set_job(insight_id: str, **fields) -> None:
    if insight_id in DELETED_RUNS and fields.get("state") != "queued":
        return  # the deleted card's run; "queued" is a new order for its id
    JOBS.setdefault(insight_id, {})[
        "updated_at"
    ] = time.time()
    JOBS[insight_id].update(fields)
    # Swept where a job ENDS rather than on a timer, because that is the one
    # moment the dict is known to have grown something prunable — and the
    # entry just written is the freshest thing in it, so neither bound can
    # take the answer somebody is about to read.
    if fields.get("state") in FINISHED_STATES:
        _prune_jobs()


# ---------------------------------------------------------------------------
# Insight storage
# ---------------------------------------------------------------------------

_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
# `generated_at` with ':' → '-' (filesystem-safe); strict so it can be
# safely joined into a path
_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}$")


def _under(base: Path, *parts: str) -> Path:
    """Join `parts` under `base` and prove the result stayed there.

    Every caller has already matched its id against `_SAFE_ID` or
    `_STAMP_RE`, neither of which can produce a separator or a dot
    segment — so this second lock never fires in practice. It is here
    because containment is then a property of the path being returned
    rather than of a regex somewhere further up the call stack: a reader
    (and a static analyser) can see the guarantee at the point the path
    is built, without going to find the pattern that made it true.
    """
    root = base.resolve()
    path = (root / Path(*parts)).resolve()
    if path != root and root not in path.parents:
        raise web.HTTPBadRequest(text="bad path")
    return path


def _insight_path(insight_id: str) -> Path:
    if not _SAFE_ID.match(insight_id):
        raise web.HTTPBadRequest(text="bad insight id")
    return _under(INSIGHTS_DIR, f"{insight_id}.json")


def _history_dir(insight_id: str) -> Path:
    if not _SAFE_ID.match(insight_id):
        raise web.HTTPBadRequest(text="bad insight id")
    return _under(INSIGHTS_DIR, "history", insight_id)


def _job_priority(job_id: str) -> int:
    """A queued job's priority: the scheduler's own runs say why they are
    here (`because`), and everything else got here because somebody
    pressed something — `_because_of`'s two kinds."""
    job = JOBS.get(job_id) or {}
    if job.get("kind") in ("fix", "plan", "doctor", "rehearse", "sweep"):
        return run_queue.PRESS
    return run_queue.SCHEDULED if str(job.get("because") or "").strip() \
        else run_queue.PRESS
