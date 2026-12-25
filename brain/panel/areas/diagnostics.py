"""The diagnostics payload, problem reports and captured runs."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import os
import platform
import subprocess
import time

from aiohttp import web

import addon_options
import atomic_write
import baselines
import capture
import chat_session
import checks
import closures
import corrections
import data_upkeep
import decision_trail
import deliveries
import devloop.canary
import doctor
import engine
import facts_store
import features
import findings_store
import health
import house_tools
import house_ui
import hypotheses
import interpret
import journal
import minecraft_companion
import push_check
import rehearsal
import reports
import run_queue
import settings_store
import shadow_findings
import thermal
import triage
import usage_pressure
import usage_store

import areas.action_gate as action_gate_area
import areas.checks as checks_area
import areas.deep_review as deep_review_area
import areas.findings as findings_area
import areas.healing as healing_area
import areas.health_api as health_api_area
import areas.jobs as jobs_area
import areas.learning as learning_area
import areas.loops as loops_area
import areas.maintainer as maintainer_area
import areas.morph_feed as morph_feed_area
import areas.notify as notify_area
import areas.notify_learn as notify_learn_area
import areas.offers as offers_area
import areas.on_time as on_time_area
import areas.outcomes as outcomes_area
import areas.replies as replies_area
import areas.requests as requests_area
import areas.resident_cases as resident_cases_area
import areas.resident_look as resident_look_area
import areas.schedule as schedule_area
import areas.status as status_area
import areas.understanding as understanding_area
import areas.weekly as weekly_area
from areas.options import SHARED_MEMORY_FILE, log_safe
from areas.common import _beat
from areas.jobs import (
    AUTH_CHECK, CHECKS_STATE, DIAGNOSTICS_FILE, DIAGNOSTICS_PUBLISH_S,
    DIAG_STATE, RESIDENT_LOOKED_INTO, _CLI_VERSION, _integration_versions,
    _triage_runs_today,
)

log = logging.getLogger("brain")

# Problem reports (panel/reports.py) are written off whichever thread noticed
# the problem: `journal.record` is synchronous and is called from the event
# loop as well as from request threads, and a report fetches the add-on log
# with a five-second budget. One worker keeps the files in order, and the
# diagnostics a report abridges are computed on that thread, never on the
# loop. `file_incident` never raises, so a fire-and-forget future is safe.
_REPORT_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="brain-reports")


def _report_async(fn, *args, **kwargs) -> None:
    """Run one `reports.*` producer on the reports thread."""
    kwargs.setdefault("diagnostics", _diagnostics_payload)
    try:
        _REPORT_EXECUTOR.submit(fn, *args, **kwargs)
    except RuntimeError:
        # The interpreter is shutting down; a report about that is one
        # nobody could read.
        pass


def _window_hours(start: float, end: float) -> float:
    return round((end - start) / 3600.0, 2)


# ---------------------------------------------------------------------------
# Diagnostics — what a bug report needs, in one payload
# ---------------------------------------------------------------------------

def _cli_version() -> str:
    """`claude --version`, probed once per process.

    Through `engine.resolve_claude_bin()`, never the bare name. The panel
    runs as root and the CLI is installed under the `claude` user's home
    with a symlink into `/root/.local/bin` — neither is on root's default
    PATH, so `["claude", "--version"]` resolves to nothing and this
    reported `unknown` on installs where Claude was working perfectly.
    That is the same "where does the CLI live" question `_claude_argv`
    answers, and two answers to it is one too many — which is exactly how
    it drifted: the resolver was written for the exec path and this probe
    kept the guess it had.

    `unknown` in a bundle is a fact nobody can supply afterwards, and it
    is the first line of every bug report about a CLI-version-dependent
    failure.
    """
    if _CLI_VERSION["value"] is None:
        try:
            out = subprocess.run([engine.resolve_claude_bin(), "--version"],
                                 capture_output=True, text=True, timeout=15)
            _CLI_VERSION["value"] = (out.stdout or out.stderr or "").strip().splitlines()[0][:80] \
                if (out.stdout or out.stderr) else "unknown"
        except (OSError, subprocess.SubprocessError, IndexError):
            _CLI_VERSION["value"] = "unknown"
    return _CLI_VERSION["value"]


_OPTION_SECRET_WORDS = ("token", "password", "secret", "api_key", "credential")


def _safe_summary(fn) -> dict:
    """A module's diagnostics summary, or a row saying it could not be read.

    `reports.faults`' rule: a payload that cannot be built must not take
    the rest of the payload down with it.
    """
    try:
        return dict(fn())
    except Exception as exc:  # noqa: BLE001
        return {"readable": False, "error": journal.scrub(str(exc))[:200]}


def _facts_summary_safe() -> dict:
    """The facts store's own summary, or a row saying it could not be
    read — `reports.faults`' rule: a payload it cannot read is a row."""
    try:
        return facts_store.summary()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}


def _waited_s(row: dict, now: float | None = None) -> int:
    """How long a waiting row has waited — from when it was last sent to
    the look (`findings_store.waiting_since`), not from when it was filed:
    "oldest waiting 328 h" was a fortnight-old row sent back to the look
    minutes earlier (reports #82)."""
    now = time.time() if now is None else now
    return max(0, int(now - findings_store.waiting_since(row)))


def _waiting_rows(rows: list[dict]) -> list[dict]:
    """The rows no look has judged: `triaging`, or `open` carrying the
    "nothing looked" record (`findings_store.late_verdict_welcome`).

    A `triaging` row a look has already judged and sent to be looked into
    (`RESIDENT_LOOKED_INTO`) is waiting for its investigation, not for a
    look, and is not counted: the fault this feeds says "waiting for a
    look", and a row the look answered is the one row that sentence is
    never true of."""
    looked = set(RESIDENT_LOOKED_INTO)
    return [f for f in rows
            if (f.get("status") == "triaging"
                and int(f.get("ts") or 0) not in looked)
            or (f.get("status") == "open"
                and (f.get("triage") or {}).get("verdict") == "untriaged"
                and not (f.get("triage") or {}).get("elevated_by_person"))]


# Whether each place brAIn is used really has its Home Assistant tools
# (`house_tools`): read off disk once, then held here.
HOUSE_TOOLS: dict = {"store": None}
HOUSE_TOOLS_FIRST_DELAY_S = 90
# How often the switch and the server's setup are read. Two small files.
HOUSE_TOOLS_POLL_S = 30


def _house_tools_store() -> dict:
    if HOUSE_TOOLS["store"] is None:
        HOUSE_TOOLS["store"] = house_tools.load()
    return HOUSE_TOOLS["store"]


def _house_tools_used() -> list[str]:
    """None while the options cannot be read: which surfaces this house
    has is not something to guess at."""
    options = addon_options.snapshot()
    return [] if options is None else house_tools.used(options)


def _house_tools_report() -> list[dict]:
    rows = house_tools.report(_house_tools_store(), _house_tools_used())
    for row in rows:
        for key in ("error", "unanswered"):
            if row.get(key):
                row[key] = journal.scrub(row[key])
    return rows


async def _look_at_house_tools(priority: int = run_queue.SCHEDULED) -> None:
    """Ask Claude Code, surface by surface, and publish what it says. It
    takes a run's seat because it starts a run's process; no model runs."""
    surfaces = _house_tools_used()
    before = await asyncio.to_thread(_house_tools_store)
    await run_queue.QUEUE.acquire(priority)
    try:
        store = await house_tools.look(surfaces, before)
    finally:
        run_queue.QUEUE.release(priority)
    HOUSE_TOOLS["store"] = store
    await asyncio.to_thread(house_tools.save, store)
    for row in await asyncio.to_thread(_house_tools_report):
        if row["state"] in house_tools.NONE_THERE:
            log.warning("%s: no Home Assistant tools (%s)%s", row["name"],
                        row["state"], f": {row['error']}" if row["error"] else "")
    await asyncio.to_thread(publish_diagnostics)


async def _house_tools_loop() -> None:
    """Twice a day, and as soon as somebody switches the tools off or on:
    that is published first, because the look itself takes a while."""
    await asyncio.sleep(HOUSE_TOOLS_FIRST_DELAY_S)
    while True:
        _beat("house_tools")
        try:
            store = await asyncio.to_thread(_house_tools_store)
            if await asyncio.to_thread(house_tools.due, store, _house_tools_used()):
                if store and await asyncio.to_thread(house_tools.moved, store):
                    await asyncio.to_thread(publish_diagnostics)
                await _look_at_house_tools()
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            log.warning("the look at brAIn's own tools failed: %s", exc)
        await asyncio.sleep(HOUSE_TOOLS_POLL_S)


async def h_house_tools_on(request: web.Request) -> web.Response:
    """⚙ › Diagnostics › Switch on: undo `/mcp` › Disable, without the
    restart that used to be the only other way, and say what is true now."""
    await run_queue.QUEUE.acquire(run_queue.PRESS)
    try:
        why = await house_tools.switch_on()
    finally:
        run_queue.QUEUE.release(run_queue.PRESS)
    if why:
        log.warning("the Home Assistant tools could not be switched on: %s", why)
        return web.json_response(
            {"error": "Claude Code did not switch them on. Restart brAIn, "
                      "which switches them on as it starts."}, status=502)
    log.info("the Home Assistant tools were switched back on")
    await _look_at_house_tools(run_queue.PRESS)
    return web.json_response(
        {"house_tools": await asyncio.to_thread(_house_tools_report)})


def _diagnostics_payload() -> dict:
    """Versions, options, the journal's last day, the stores' shapes, the
    last checks pass, the daemon roll-call and the auth verdict.

    No prompts, no replies, no entity states — the shape of what happened,
    never the house itself. Error strings pass through journal.scrub. The
    same payload is served on /api/diagnostics, written to the shared
    volume for the integration's Download-diagnostics button, and bundled
    by `brain report`, so there is one answer to "what state is brAIn in".
    """
    settings = settings_store.load()
    options = addon_options.snapshot() or {}
    safe_options = capture.redact({
        k: v for k, v in options.items()
        if not any(w in k for w in _OPTION_SECRET_WORDS)})
    # `learning` is ⚙ › Features › Learning loop now (the option is only
    # its default), and run.sh starts the consolidator and the study
    # watcher by the switch: health asks the switch, or a house that turned
    # learning off in ⚙ reads as two dead daemons.
    safe_options["learning"] = features.learning_on()
    listing = findings_store.listing()
    rows = listing.get("findings") or []
    by_status: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for f in rows:
        by_status[f.get("status", "?")] = by_status.get(f.get("status", "?"), 0) + 1
        by_severity[f.get("severity", "?")] = by_severity.get(f.get("severity", "?"), 0) + 1
    try:
        memory_bytes = SHARED_MEMORY_FILE.stat().st_size
    except OSError:
        memory_bytes = 0
    try:
        usage = usage_store.budget_state(settings)
    except Exception:  # noqa: BLE001 — a diagnostics payload must not fail on one reader
        usage = {}
    _baseline_store = baselines.load()
    _closure_store = closures.load()
    _thermal_store = thermal.load()
    payload = {
        "generated_at": int(time.time()),
        "versions": {
            "addon": os.environ.get("ADDON_VERSION", "dev"),
            "claude_cli": _cli_version(),
            # The integration Home Assistant has loaded, and whether a
            # restart is owed to load the one this add-on deployed.
            "integration": _integration_versions(),
            "python": platform.python_version(),
            "machine": platform.machine(),
        },
        # How often brAIn started in the last day, on which release, and how
        # many of those starts were asked to stop.
        "starts": _safe_summary(devloop.canary.started),
        "options": safe_options,
        "house_tools": _house_tools_report(),
        "settings": {k: settings.get(k) for k in (
            "auto_enabled", "plan", "budget_percent", "budget_no_limit",
            "gather_mode",
            "terminal_ui", "onboarded", "chat_model")},
        "auth": {
            "state": AUTH_CHECK.get("state"),
            "checked_at": AUTH_CHECK.get("checked_at"),
            "error": journal.scrub(AUTH_CHECK.get("error") or ""),
            "limited": AUTH_CHECK.get("limited") or "",
        },
        "journal": journal.summary(24),
        "journal_tail": journal.tail(30),
        "findings": {
            "open": listing.get("open", 0),
            "by_status": by_status,
            "by_severity": by_severity,
            "settled": len(findings_store.settled_listing()),
            # How long the oldest row still waiting for a look has waited.
            # `by_status` already carries the count and a count is not the
            # question: three rows waiting is a drain a minute from now,
            # and three rows that have waited since Tuesday is a drain that
            # stopped. Past `triage.STALE_S` the next drain shows them and
            # says nothing looked, so a number above it is the window
            # between the two.
            "triage_oldest_wait_s": max(
                [int(time.time() - f["ts"]) for f in rows
                 if f["status"] == "triaging"] or [0]),
            # Rows past `triage.SHOW_AFTER_S` still waiting for that look:
            # shown on the feed and counted in `open` above.
            "waiting_look": len([f for f in rows if f.get("waiting_look")]),
            # Rows nothing has finished looking at: still `triaging`, or on
            # the list only because silence surfaced them (`untriaged`).
            # Computed once here so `reports.faults` stays pure over it.
            "waiting_for_look": len(_waiting_rows(rows)),
            "waiting_for_look_oldest_s": max(
                [_waited_s(f) for f in _waiting_rows(rows)]
                or [0]),
            "triage_runs_today": _triage_runs_today(time.time()),
            "triage_runs_per_day": triage.MAX_PER_DAY,
            "scorecard": notify_learn_area._scorecard(),
            # Rules a mute suggestion is waiting about on the queue: the
            # fault list points at the question instead of repeating it.
            "mute_offers_open": notify_learn_area._mute_offers_open(),
            # Which producers the homeowner has switched off. A quiet check
            # and a muted one look identical from the list, and only one
            # of them is a fault worth reading the log about.
            "muted": [m["source"] for m in findings_area._muted_rows()],
        },
        "memory": {
            "document_bytes": memory_bytes,
            "hypotheses_open": len(hypotheses.list_all("open")),
            "facts": _facts_summary_safe(),
        },
        "checks": CHECKS_STATE["last"],
        # The catalog's own title for each check the last pass skipped or
        # broke, so the fault list names a check in words (`reports.faults`
        # is pure and cannot ask the catalog itself).
        "check_titles": notify_learn_area._check_titles(CHECKS_STATE["last"]),
        # Which parts of Home Assistant brAIn has looked at, per area: when,
        # whether every check in it could look, and what it found — one
        # line each, off the record every pass keeps (`checks.coverage`).
        "coverage": _safe_summary(
            lambda: checks.coverage.summary(checks.coverage.load(),
                                            checks.CHECKS)),
        # What brAIn decided not to say, counted by reason over the last
        # day, and whether the trail can be read or written at all: a
        # trail that stopped writing makes every "why didn't you tell me"
        # read as "no record", which is a different answer.
        "decisions": _safe_summary(decision_trail.summary),
        # How often a typed sentence was read rather than pattern-matched,
        # and why it fell back when it did — a reader that has silently
        # stopped working leaves every box doing the old thing.
        "interpreter": _safe_summary(interpret.summary),
        "morph": _safe_summary(morph_feed_area._morph_diagnostics),
        "minecraft": _safe_summary(minecraft_companion.summary),
        "corrections": {**{k: v for k, v in replies_area.CORRECTION_STATE.items()},
                        **_safe_summary(corrections.summary)},
        # The last deep run's verdict — three facts, never the transcript.
        # A bug report needs to know whether every face was walked, when,
        # and which one broke; the stage list is a page of prose and
        # belongs on the screen that asked for it.
        "doctor_deep": doctor.summary(),
        # And the other costed check: what the checks and the model
        # scored against defects whose ground truth is known by
        # construction. The one number in this payload that is
        # about the PROMPT rather than about the house.
        "rehearsal": rehearsal.summary(),
        # Numbers, not the buckets: a bug report needs to know whether the
        # house has been measured and when, not a month of hourly medians
        # for four hundred sensors.
        "baselines": {
            "built_at": _baseline_store.get("built_at", 0),
            "measured": len(_baseline_store.get("entities") or {}),
            "asked": _baseline_store.get("asked", 0),
            # What the nightly cap left out, and how many were never
            # candidates (no mean to bucket, or a settings-page sensor):
            # a sensor past the cap is one every reader is blind to.
            "eligible": _baseline_store.get(
                "eligible", _baseline_store.get("asked", 0)),
            "cut": _baseline_store.get("cut_count", 0),
            "cut_sample": list(_baseline_store.get("cut") or []),
            "skipped": dict(_baseline_store.get("skipped") or {}),
            "categories_read": _baseline_store.get("categories_read"),
            "tz": _baseline_store.get("tz", ""),
            "stale": (baselines.is_stale(_baseline_store)
                      if _baseline_store.get("built_at") else True),
            "last": checks_area.BASELINE_STATE["last"],
        },
        # A hold queue nobody can see is a queue that silently swallows.
        # The count and the oldest stamp are what tell "quiet hours are
        # working" apart from "the flush loop has died holding four
        # findings since Tuesday" — which is the failure this file exists
        # to make visible from outside.
        "notify": notify_area._notify_diagnostics(),
        # What was mended while the house slept, and — when nothing was —
        # why not. "It is off", "it is not the window yet" and "this house
        # has no measured settle time and no quiet hours" are three
        # different silences, and only the last one needs anything doing.
        "healing": healing_area._healing_diagnostics(),
        # The two things that decide when a person hears from brAIn, and
        # both are invisible from outside: a rhythm that never gathered
        # enough days looks exactly like one that did and chose 07:00.
        "rhythm": learning_area._rhythm_diagnostics(),
        # The week's own report: whether it is on, which day it goes, and
        # what the last gather actually held. A report that has never
        # sent because nothing was worth reporting reads, from outside,
        # exactly like one whose loop died in March.
        "weekly": weekly_area._weekly_diagnostics(),
        # Tidy, the upgrade advisor, the overnight health check, the house
        # book and the access review: run, held (and why), or failed.
        "maintainer": maintainer_area._maintainer_diagnostics(),
        # Whether each of these still comes: a report that stopped looks,
        # from every row above, like one with nothing to say.
        "on_time": _safe_summary(
            lambda: on_time_area.diagnostics(time.time())),
        # What brAIn's own folder takes, folder by folder, what the daily
        # tidy removed, and what the newest backup is made of.
        "storage": _safe_summary(data_upkeep.summary),
        "deep_review": deep_review_area._deep_review_diagnostics(),
        "cameras": deep_review_area._camera_diagnostics(),
        # Answers given in the To-do app or on a notification, on
        # their way back to the one store that owns them.
        "finding_requests": requests_area._requests_diagnostics(),
        # What you do by hand, and what has been offered because of it.
        # An empty Proposals tab reads the same whether the miner found
        # no habit or the ledger has been empty for a month.
        "routines": learning_area._routines_diagnostics(),
        # When each learning loop last produced something: a loop that
        # had work and has gone quiet for a fortnight is a health problem
        # (#1906); one with nothing to do is not (#1925, #1926).
        "learning": learning_area._learning_diagnostics(),
        "proposals": learning_area._proposals_diagnostics(),
        # Numbers, not the buckets: a bug report needs to know whether
        # the house has been watched and when, not 168 fractions for
        # sixty doors.
        "closures": {
            "built_at": _closure_store.get("built_at", 0),
            "measured": len(_closure_store.get("entities") or {}),
            "asked": _closure_store.get("asked", 0),
        },
        # Same rule: the shapes, not the watts. How many machines have a
        # profile is the question a bug report needs — "no chores this
        # week" and "nothing here has a power sensor" look identical
        # from every other surface.
        "appliances": requests_area._appliance_summary(),
        # Same rule again, plus the one field that is not a count: with
        # no outdoor sensor there is no thermal model at all, and that is
        # a sentence rather than a zero — "no climate findings" and "no
        # room could be measured against anything" look identical from
        # every other surface, and only one of them is a house that is
        # fine.
        "thermal": {
            "built_at": _thermal_store.get("built_at", 0),
            "measured": len(_thermal_store.get("rooms") or {}),
            "asked": _thermal_store.get("asked", 0),
            "outdoor": _thermal_store.get("outdoor", ""),
            # Why that sensor, and whether a person chose it: every room's
            # model is measured against it, and a reference nobody can
            # check is one nobody can correct.
            "outdoor_source": _thermal_store.get("outdoor_source", ""),
            "outdoor_why": _thermal_store.get("outdoor_why", ""),
            "coldest": _thermal_store.get("coldest"),
            "reason": _thermal_store.get("reason", ""),
            # Each room considered and left out, and why — one measured of
            # nine is a fault or a floor, and only the reasons say which.
            "unmeasured": {
                eid: str((left or {}).get("reason") or "")[:200]
                for eid, left in sorted(
                    (_thermal_store.get("unmeasured") or {}).items())[:20]
                if isinstance(left, dict)},
            "unmeasured_count": len(_thermal_store.get("unmeasured") or {}),
        },
        # How many conversations the chat is holding open, how many are
        # answering, and what the cap is. A session the cap stopped and one
        # that crashed leave the same silence otherwise.
        "chat": chat_session.registry().summary(),
        # Whether the analyst's prompts are being sampled, how many runs
        # are on disk, and how many of those an ending has labelled.
        # Numbers only — the captures themselves are never bundled: this
        # payload is what gets attached to a public issue.
        "capture": capture.stats(bool(settings.get("capture"))),
        # Checks that run and are not on the tab, and how much of what
        # they said something else said too. No automatic promotion — this
        # is the number a person reads before moving an id out of
        # `checks.SHADOW`, which is a code change.
        "shadow_checks": shadow_findings.diagnostics(),
        # The attention loop: what is queued, what is waiting, what the
        # day has cost, and what it is watching. Three silences look
        # identical from every other surface — a house with nothing
        # happening, a queue that stopped draining, and a loop holding
        # everything because a gate said no — and each has its own number
        # here.
        "resident": resident_cases_area._resident_diagnostics(),
        # What the Resident decided, graded against what the household did
        # next: a log nothing writes and a join that stopped running read
        # identically from every other screen.
        "outcomes": outcomes_area._outcomes_diagnostics(),
        # And the subscription under it. A socket that never connected, one
        # that is reading nothing because the house is quiet, and one that
        # is dropping everything because something is flooding it are three
        # different faults that look the same from outside.
        "eventbus": (jobs_area.EVENT_BUS.stats() if jobs_area.EVENT_BUS else
                     {"connected": False,
                      "idle_reason": "the event bus has not been started"}),
        # What brAIn understands about the house: the entity readings, the
        # situation and what is coming up. Each can stop quietly — a read
        # held by a gate, a frame nobody rebuilt, a calendar that would
        # not answer — and each says which here.
        "understanding": understanding_area._understanding_diagnostics(),
        # Each stopped daemon carries why it is correctly absent, when it
        # is (`health.not_used_reason`): the classic assist listener on a
        # fast-mode install read "not running" beside a verdict of fine.
        "daemons": health_api_area._annotate_daemons(health_api_area._daemon_rollcall(), safe_options),
        # Which of those this configuration asked for, beside the bare
        # roll-call: `assist_listener: false` on a fast-mode install is the
        # classic listener correctly absent, and a reader handed only the
        # roll-call reported it as voice being down. Health's own answer,
        # never a second derivation.
        "daemons_expected": sorted(health.expected_daemons(safe_options)),
        # The panel's own loops — the generation worker, the scheduler, the
        # checks — alive or not, and when each last went round. A dead
        # worker is cards and fixes queued for ever with every other
        # surface saying "queued", which `health.problems` now names.
        "loops": loops_area._loop_health(),
        # Every Claude run the server starts takes a seat here; who holds
        # one and who waits is what tells "brAIn is busy" from "stuck".
        "claude_runs": run_queue.stats(),
        # What brAIn has changed and whether it held, the action gate's
        # answers and the tripwire — each of which can stop silently.
        "acting": action_gate_area._acting_diagnostics(),
        # The counts above and under `resident` start again with the panel;
        # these are the same ones over the last 30 days.
        "counted": _safe_summary(resident_cases_area._counted_diagnostics),
        "usage": {
            **{k: usage.get(k) for k in ("source", "used_percent", "limits")},
            # When a finished run last told the tracker to ask. The
            # heartbeat is slow on purpose, so "the figure is 40 minutes
            # old" and "nothing has run since Tuesday" are different
            # reports of the same stale number, and only one of them is
            # something to look into.
            "nudged_at": int(usage_store.nudged_at()) or None,
            # When the account's windows reset, and whether the scheduler
            # is holding the cards for a usage limit right now — what the
            # fault row for a run of refused runs names as the way out.
            **{k: usage.get(k) for k in ("resets_at", "week_percent",
                                         "week_resets_at")},
            "rate_limit": schedule_area._rate_limit_health(),
            # When automatic work stopped in the last day, until when, and
            # for what: the two above are gone the moment they end.
            "pauses": usage_pressure.pauses(),
            # The automations that call brAIn and failed while the limit
            # refused its runs, which the fault row names as affected
            # rather than each being a problem of its own (#1669).
            "limit_affected": list(dict.fromkeys(
                offers_area.LIMIT_AFFECTED + offers_area.SRE_LIMIT_AFFECTED))[:6],
            # Checks waiting for the next usage window (#1674), for the
            # health card's line.
            "deferred_checks": list(resident_look_area.DEFERRED_CHECKS["names"]),
        },
    }
    # Derived last, from everything above it. The verdict is part of the
    # payload rather than a route of its own so that the panel, the mirror,
    # the integration's sensor and `brain report` cannot disagree about
    # whether brAIn is working — which is exactly the kind of drift a second
    # copy of a rule produces.
    payload["health"] = health.verdict(payload, safe_options)
    status_area._note_health(payload["health"])
    # The status line, from the verdict just computed: the mirror and the
    # Download-diagnostics bundle say what the panel's status line says.
    payload["status"] = status_area._brain_status(settings, usage or None)
    payload["counts"] = status_area._counts()
    # The house's layer over this page: names and sizes, never contents.
    payload["house_ui"] = house_ui.summary()
    # And the flat sweep, derived last for the same reason and from the
    # same payload the report reads — so ⚙ → Diagnostics, the mirror,
    # Home Assistant's Download-diagnostics button and `brain report` all
    # answer "what is wrong with this install" with one list. `health` is
    # the VERDICT (a state and a sentence, and deliberately only the worst
    # thing); this is the inventory, and the two are different questions:
    # a check that could not look, a rehearsal that left something behind
    # and a producer the homeowner keeps marking Wrong are all faults and
    # none of them is brAIn failing to work.
    payload["faults"] = reports.faults(payload)
    return payload


def publish_diagnostics() -> None:
    """Write the payload to the shared volume, and notice the verdict moving.

    The mirror is skipped on a dev checkout (no /config), logged and
    swallowed otherwise: it is derived. The health comparison rides here
    because this is the one place the verdict is computed on a schedule —
    the panel kept no previous verdict anywhere, so `ok` on Monday and
    `degraded` on Tuesday were two files nobody diffed. `reports.note_health`
    keeps the last state in /data and files one problem report when it
    leaves `ok`; a dev checkout with no /data skips that too.
    """
    DIAG_STATE["published_at"] = time.time()
    mirror = DIAGNOSTICS_FILE.parent.parent.exists()
    if not mirror and not reports.tracks_health():
        return
    try:
        payload = _diagnostics_payload()
    except Exception as exc:  # noqa: BLE001
        log.debug("diagnostics payload failed: %s", exc)
        return
    reports.note_health(payload.get("health") or {}, payload)
    if not mirror:
        return
    try:
        DIAGNOSTICS_FILE.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(DIAGNOSTICS_FILE, payload)
    except Exception as exc:  # noqa: BLE001
        log.debug("diagnostics mirror write failed: %s", exc)


async def publish_if_due(since: float = 0.0) -> bool:
    """Publish once `DIAGNOSTICS_PUBLISH_S` has gone by. Never raises.

    Asked by two loops, the checks' and the scheduler's: with one asking, that
    loop getting stuck also silenced the verdict that would have said so. The
    stamp is taken here, before anything is awaited, so the two never publish
    the same hour twice. ``since`` is what to count from before the first
    publish, for the loop that must not be the one to make it."""
    now = time.time()
    if now - (DIAG_STATE["published_at"] or since) < DIAGNOSTICS_PUBLISH_S:
        return False
    DIAG_STATE["published_at"] = now
    try:
        await asyncio.to_thread(publish_diagnostics)
    except Exception as exc:  # noqa: BLE001 — a mirror, never the loop
        log.warning("brAIn could not publish its state: %s", exc)
    return True


async def h_diagnostics(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_diagnostics_payload))


async def h_terminal_tmux(request: web.Request) -> web.Response:
    """Whether the panel opens its terminal windows on the tmux server ttyd
    shows (`chat_session.terminal_tmux_check`); `ha-selftest` asks it,
    because only root can see both servers."""
    return web.json_response(
        await asyncio.to_thread(chat_session.terminal_tmux_check))


DELIVERY_FIELDS = ("id", "at", "kind", "service", "title", "ok", "error",
                   "outcome", "action", "after_s")


def _deliveries_window(hours: float, limit: int,
                       now: float | None = None) -> dict:
    """The ledger's last `hours`, newest first, as the MCP tool reads it.

    The receipt a conversation lacked: "I can't confirm it arrived" was the
    only answer a model could give about brAIn's own alerts, because the
    ledger that says when each went, where, and whether Home Assistant
    refused it was readable by nothing a conversation has. Titles, never
    bodies: the question is whether it went, not what it said.
    """
    now = time.time() if now is None else float(now)
    folded = deliveries.fold(now)
    if folded is None:
        return {"readable": False, "rows": []}
    rows = []
    for row in folded:
        if now - float(row.get("at") or 0) > hours * 3600:
            break
        rows.append({k: row[k] for k in DELIVERY_FIELDS if k in row})
        if len(rows) >= limit:
            break
    return {"readable": True, "rows": rows}


async def h_deliveries(request: web.Request) -> web.Response:
    try:
        hours = max(1.0, min(24.0 * 14, float(request.query.get("hours") or 24)))
        limit = max(1, min(100, int(request.query.get("limit") or 20)))
    except ValueError:
        raise web.HTTPBadRequest(text="hours and limit are numbers") from None
    return web.json_response(
        await asyncio.to_thread(_deliveries_window, hours, limit))


async def h_push_refused(request: web.Request) -> web.Response:
    """Whether the push something else in this app just sent to a phone was
    refused after Home Assistant took it: `{"refused": why}`, "" where
    nothing says so. `since` is when it was sent."""
    try:
        since = float(request.query.get("since") or 0)
    except ValueError:
        raise web.HTTPBadRequest(text="since is a time") from None
    return web.json_response({"refused": await push_check.refused_now(
        request.query.get("service") or "", since)})


# ---------------------------------------------------------------------------
# Problem reports — the ⚙ dialog's Problems section and `brain report`
# ---------------------------------------------------------------------------

async def h_reports_list(request: web.Request) -> web.Response:
    rows = await asyncio.to_thread(reports.list_reports)
    return web.json_response({
        "reports": rows,
        "dir": str(reports.REPORTS_DIR),
        "available": reports.available(),
        "max": reports.MAX_REPORTS,
    })


async def h_report_get(request: web.Request) -> web.Response:
    text = await asyncio.to_thread(reports.read_report, request.match_info["name"])
    if text is None:
        return web.json_response({"error": "no such report"}, status=404)
    return web.Response(text=text, content_type="text/plain", charset="utf-8")


async def h_report_delete(request: web.Request) -> web.Response:
    ok = await asyncio.to_thread(reports.delete_report, request.match_info["name"])
    if not ok:
        return web.json_response({"error": "no such report"}, status=404)
    return web.json_response({"deleted": True})


async def h_reports_copy(request: web.Request) -> web.Response:
    """Several reports as one text, separated, for one paste."""
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response({"error": "invalid JSON"}, status=400)
    names = (body or {}).get("names") if isinstance(body, dict) else None
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        return web.json_response({"error": "names must be a list of file names"},
                                 status=400)
    text = await asyncio.to_thread(reports.combined, names[:reports.MAX_REPORTS])
    return web.Response(text=text, content_type="text/plain", charset="utf-8")


async def h_reports_run(request: web.Request) -> web.Response:
    """Write one report now — the manual kind, carrying the FULL diagnostics
    payload rather than the abridged subset a failure files. `brain report`
    and ⚙'s "Copy for a bug report" both come through here, so there is one
    shape of file whoever asked."""
    if not reports.available():
        return web.json_response(
            {"error": f"{reports.REPORTS_DIR} is not available — /share is not "
                      "mapped, so there is nowhere Home Assistant can see to "
                      "write a report"}, status=503)

    def run() -> str | None:
        payload = _diagnostics_payload()
        full = json.dumps(payload, indent=1, ensure_ascii=False, default=str)
        return reports.file_incident(
            "manual", "report requested",
            "Somebody asked for a report, in ⚙ → Diagnostics or with `brain report`. "
            "Nothing failed to produce this file.",
            "Read it before attaching it to an issue: entity and area names "
            "are in it. The passwords, keys and home addresses brAIn "
            "recognises are taken out.",
            diagnostics=payload, dedup=False,
            extra_text="--- diagnostics (full) ---\n" + full)

    name = await asyncio.to_thread(run)
    if not name:
        return web.json_response({"error": "the report could not be written; "
                                           "the add-on log says why"}, status=500)
    return web.json_response({"name": name, "path": str(reports.REPORTS_DIR / name)})


# ---------------------------------------------------------------------------
# Captured runs — reviewable before anything leaves the add-on
# ---------------------------------------------------------------------------

async def h_capture_list(request: web.Request) -> web.Response:
    """One row per captured run: when, what, how many findings, how many
    endings have labelled them."""
    settings = await asyncio.to_thread(settings_store.load)
    return web.json_response({
        "enabled": bool(settings.get("capture")),
        "captures": await asyncio.to_thread(capture.listing),
        "max_files": capture.CAPTURE_MAX_FILES,
        "export_dir": str(capture.EXPORT_DIR),
    })


async def h_capture_get(request: web.Request) -> web.Response:
    """One whole capture, as it is on disk. Already redacted — the file is
    written that way, so there is no unredacted copy for this to leak."""
    entry = await asyncio.to_thread(capture.read, request.match_info["run_id"])
    if entry is None:
        return web.json_response({"error": "no such capture"}, status=404)
    return web.json_response(entry)


async def h_capture_export(request: web.Request) -> web.Response:
    """Copy one capture to /share, which is the one route out of the add-on.

    Deliberately a press rather than anything automatic: everything above
    this line keeps the file in /data, where Home Assistant cannot see it
    and a backup does not carry it.
    """
    path, error = await asyncio.to_thread(
        capture.export, request.match_info["run_id"])
    if error:
        return web.json_response(
            {"error": error},
            status=404 if "no capture" in error else 500)
    log.info("exported capture %s to %s", log_safe(request.match_info["run_id"]), path)
    return web.json_response({"ok": True, "path": path})


async def h_capture_delete(request: web.Request) -> web.Response:
    gone = await asyncio.to_thread(capture.delete, request.match_info["run_id"])
    if not gone:
        return web.json_response({"error": "no such capture"}, status=404)
    return web.json_response({"ok": True})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/diagnostics", h_diagnostics)
    app.router.add_post("/api/house-tools/on", h_house_tools_on)
    app.router.add_get("/api/terminal/tmux", h_terminal_tmux)
    app.router.add_get("/api/deliveries", h_deliveries)
    app.router.add_get("/api/push-refused", h_push_refused)
    app.router.add_get("/api/reports", h_reports_list)
    # The two fixed names before the {name} pattern, which would otherwise
    # answer them with a 405.
    app.router.add_post("/api/reports/copy", h_reports_copy)
    app.router.add_post("/api/reports/run", h_reports_run)
    app.router.add_get("/api/reports/{name}", h_report_get)
    app.router.add_delete("/api/reports/{name}", h_report_delete)
    app.router.add_get("/api/capture", h_capture_list)
    app.router.add_get("/api/capture/{run_id}", h_capture_get)
    app.router.add_post("/api/capture/{run_id}/export", h_capture_export)
    app.router.add_delete("/api/capture/{run_id}", h_capture_delete)
