"""House checks: running them, and offering what they find to the Resident."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time

from aiohttp import web

import addon_options
import appliances
import baselines
import checks
import chore_clear
import cited
import closures
import devloop.canary
import findings_store
import garden_facts
import journal
import left_out
import manual_ledger
import minecraft_facts
import morph_bridge
import night_jobs
import override_ledger
import rhythm
import rhythm_things
import routines
import schedule_store
import shadow_findings
import signals
import thermal
import todo_store
import triage
from checks._util import House

import areas.diagnostics as diagnostics_area
import areas.learning as learning_area
import areas.look_context as look_context_area
import areas.maintainer as maintainer_area
import areas.notify_learn as notify_learn_area
import areas.offers as offers_area
import areas.on_time as on_time_area
import areas.outcomes as outcomes_area
import areas.replies as replies_area
import areas.signals_in as signals_in_area
import areas.status as status_area
import areas.stop_watching as stop_watching_area
import areas.understanding as understanding_area
from areas.options import ADDON_VERSION
from areas.common import _NAMES, _beat, _quiet_hours
from areas.jobs import (
    CHECKS_FIRST_DELAY_S, CHECKS_STATE, CHECKS_TICK_S,
)

log = logging.getLogger("brain")

# -- findings: what's broken, and what brAIn did about it -------------------

def _finding_ts(request: web.Request) -> int:
    try:
        return int(request.match_info["ts"])
    except ValueError:
        raise web.HTTPBadRequest(text="bad finding id")


# What a press on a card whose case has already gone answers (#1947): a
# card drawn from the page's last read, ended meanwhile somewhere else (a
# chat, the phone, Morph, another tab). Typed, so the panel takes the card
# off the screen and says this sentence, rather than reading "no such
# case" out of the error's text.
GONE_WORDS = ("That was already dealt with somewhere else, "
              "so it is off the list now.")
# One of brAIn's guesses leaves the list with nobody having dealt with it:
# its time ran out, or brAIn withdrew it.
GUESS_GONE_WORDS = ("brAIn isn't asking that any more, "
                    "so this answer wasn't saved.")


def _gone(case_id: str = "") -> web.HTTPNotFound:
    """The 404 a card's press gets when its case or finding is gone."""
    words = GUESS_GONE_WORDS if case_id.startswith("h:") else GONE_WORDS
    return web.HTTPNotFound(
        text=json.dumps({"error": words, "gone": True}),
        content_type="application/json")


def _finding_or_404(request: web.Request) -> dict:
    finding = findings_store.get(_finding_ts(request))
    if finding is None:
        raise _gone()
    return finding


# ---------------------------------------------------------------------------
# House checks — findings that cost nothing (panel/checks)
# ---------------------------------------------------------------------------

def eff_checks_interval_hours() -> float:
    """The `checks_interval_hours` option: live from the Supervisor when it
    can be read, the run.sh export otherwise. 0 means "never on a timer"."""
    snap = addon_options.snapshot() or {}
    raw = snap.get("checks_interval_hours",
                   os.environ.get("BRAIN_CHECKS_INTERVAL_HOURS", "6"))
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 6.0


def _record_overrides(snapshot: dict, now: float) -> int:
    """Keep the overrides this pass saw. Never fails the pass that saw them.

    `actions.py` persists nothing on purpose, and this is the deliberate
    exception: overrides are a handful of rows a week, and *"you undo
    this every weekday morning"* is a sentence about weeks that one day
    of logbook cannot produce. See `override_ledger`'s own docstring for
    why that is a narrower claim than the timeline this does not keep.
    """
    mined = snapshot.get("actions") or {}
    if not mined.get("available"):
        # "I could not look" is not "nothing happened" — the same rule
        # `clear_resolved` follows about a check that could not run.
        return 0
    try:
        return override_ledger.record(mined.get("overrides") or [], now)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail
        # the pass it is accounting for; same rule as `journal.record`.
        log.warning("could not file this pass's overrides: %s", exc)
        return 0


def _record_rhythm(snapshot: dict, now: float) -> int:
    """File the first and last minute somebody did something on each day this
    pass saw (`rhythm.record`).

    Same shape and the same reason as `_record_overrides`: the window is
    a day and the question is about a fortnight, so somebody has to keep
    the two numbers a day reduces to. Two per day is not a timeline.
    """
    mined = snapshot.get("actions") or {}
    if not mined.get("available"):
        return 0
    try:
        tz, _name = baselines.house_timezone()
        return rhythm.record(mined.get("actions") or [], tz, now,
                             states=snapshot.get("states") or {},
                             starts=mined.get("starts") or (),
                             sensors=rhythm_things.used_by_hand(
                                 snapshot.get("states") or {},
                                 snapshot.get("entities"),
                                 snapshot.get("devices")),
                             by_hand=manual_ledger.load().get("rows"))
    except Exception as exc:  # noqa: BLE001 — accounting must not fail the
        # pass it is accounting for; same rule as `journal.record`.
        log.warning("could not file this pass's rhythm: %s", exc)
        return 0


def _record_garden(snapshot: dict, now: float) -> int | None:
    """Keep one fact per crop with the garden's season so far
    (`garden_facts`), read off the states this pass already fetched. None
    when the garden could not be read — the facts are left as they were."""
    try:
        return garden_facts.sync(snapshot.get("states") or {}, now)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail the
        # pass it is accounting for; same rule as `journal.record`.
        log.warning("could not file the garden's season: %s", exc)
        return None


def _record_game(snapshot: dict, now: float) -> int | None:
    """Keep what brAIn learned in the game as facts, one per person
    and key (`minecraft_facts`), read off its memory file. None when it
    could not be read. `snapshot` is the pass's, unused: the memory is
    brAIn's own, not a sensor's."""
    try:
        return minecraft_facts.sync(now)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail the
        # pass it is accounting for; same rule as `journal.record`.
        log.warning("could not file what brAIn learned in the game: %s", exc)
        return None


def _record_routines(snapshot: dict, now: float) -> int:
    """File the person-caused moves this pass saw, for the habit miner.

    The third and last of these, and the narrowest: only changes a
    *person* caused, only in the domains a time trigger can act on, and
    an automated move kept as one timestamp per key rather than as a row.
    See `routines.py` for why that is not the timeline `actions.py`
    refuses to keep.
    """
    mined = snapshot.get("actions") or {}
    if not mined.get("available"):
        return 0
    try:
        return routines.record(mined.get("actions") or [], now)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail the
        # pass it is accounting for; same rule as `journal.record`.
        log.warning("could not file this pass's routines: %s", exc)
        return 0


def _record_manual(snapshot: dict, now: float) -> int:
    """File the manual actions this pass saw, for "odd for this house".

    The fourth of these and the widest in domain but the narrowest in
    claim: only what a *person* or a *voice command* caused, only on the
    domains where reaching for a control is a decision, and never on the
    ones `manual_ledger.EXCLUDED` leaves out. Same shape
    and the same reason as `_record_overrides`: the window is a day and
    the question is about a fortnight.
    """
    mined = snapshot.get("actions") or {}
    if not mined.get("available"):
        # "I could not look" is not "nobody did anything" — `clear_resolved`'s
        # rule, and here it is the difference between a quiet house and a
        # logbook that 404'd.
        return 0
    try:
        return manual_ledger.record(mined.get("actions") or [], now)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail the
        # pass it is accounting for; same rule as `journal.record`.
        log.warning("could not file this pass's manual actions: %s", exc)
        return 0


async def run_checks(reason: str = "schedule") -> dict:
    """One pass of every house check, applied to the findings store.

    Three moves after the checks run, in this order: file what is new
    (``add_many`` dedupes against everything ever reported, so a re-report
    is silent), refresh the details of what is already on the list (the
    text is stable, the number in the detail is not), then clear open rows
    that a check which RAN no longer reports. Only checks that ran may
    clear — a check whose data could not be fetched said nothing, and
    nothing is not "the problem went away".

    A second caller while a pass is in flight gets the last summary back
    with an error rather than a second pass: two passes racing would file
    and clear against each other.

    Rows from a check in `checks.SHADOW` take the same three moves against
    a **different file** (`shadow_findings`) — a check being trialled runs
    and reaches nobody. It is a separate store rather than a status
    because `add_many` dedupes across every status and the settled ledger,
    so a shadow row sharing the file could suppress a real report of the
    same problem: a rule nobody has agreed to yet, silencing the analyst.
    """
    if CHECKS_STATE["running"]:
        return {"error": "a checks pass is already running",
                **(CHECKS_STATE["last"] or {})}
    CHECKS_STATE["running"] = True
    started = time.time()
    try:
        snapshot = await checks.snapshot.collect(started, look=True)
        snapshot["quiet_from"] = (await asyncio.to_thread(_quiet_hours))[0]
        look_context_area._note_registry(snapshot)
        maintainer_area._note_access(snapshot, started)
        await asyncio.to_thread(on_time_area.note, started)
        # Filed BEFORE the checks run, so this pass's own overrides count
        # toward the pattern the check is about to read. The ledger is
        # deduped on the event, which is what makes that safe: passes run
        # every few hours over a day-long window, so the same override is
        # offered four or five times and only the first one lands.
        await asyncio.to_thread(_record_overrides, snapshot, started)
        await asyncio.to_thread(_record_rhythm, snapshot, started)
        await asyncio.to_thread(_record_routines, snapshot, started)
        await asyncio.to_thread(_record_manual, snapshot, started)
        await asyncio.to_thread(_record_garden, snapshot, started)
        await asyncio.to_thread(_record_game, snapshot, started)
        result = checks.run_all(snapshot, started)
        offers_area._note_limit_affected(result, snapshot)
        if isinstance(snapshot.get("reads_unit"), dict):
            stop_watching_area.OWNER_UNITS.clear()
            stop_watching_area.OWNER_UNITS.update(snapshot["reads_unit"])

        def apply() -> tuple[list[dict], int, list[dict], dict]:
            ran_sources = checks.sources_ran(result["ran"])
            # Filed as waiting to be looked at rather than as work
            # (`triage.gate`), which every producer does now. Nothing is
            # hidden by this on its own: a row only leaves `triaging` for
            # `held` when a run says so about that row, and every other
            # ending is `open`.
            # A To Do item whose reading fell past its trigger stops holding
            # its entity's reports before this pass files them (#1864).
            if (snapshot.get("available") or {}).get("states"):
                todo_store.wake_worse(snapshot.get("states") or {}, started)
                # What a row is read against as it is filed (`same_look`) and
                # just before it is shown (`findings_store.holds_now`, #722);
                # the bus keeps it current.
                findings_store.seed_states(snapshot.get("states") or {})
            found = result["findings"]
            try:
                chore_clear.back_again(found, started)
            except Exception as exc:  # noqa: BLE001 — never the pass
                log.warning("could not bring back closed chores: %s", exc)
            created = findings_store.add_many(signals_in_area._gated(found))
            # What the frost warning said this season, so the next cold
            # night no colder says nothing again (#2412).
            filed = look_context_area._filed_rows(found, created)
            checks.thermal.note_frost_told(filed)
            checks.registry.note_new_devices(filed)
            checks.doors.note_told(snapshot, found, filed, started)
            raised, over = triage.as_raised(found)
            refreshed = findings_store.refresh_details(raised)
            left_out.settle(snapshot)
            try:
                cited.settle(dict(_NAMES))
            except Exception as exc:  # noqa: BLE001 — never the pass
                log.warning("could not read the quoted answers again: %s", exc)
            # A "for now" snooze whose thing reports again is over early
            # (`findings_store.wake_returned`): woken before the clear, so a
            # check that no longer finds it clears it this pass, and Morph's
            # suggestion to remove that thing's card ends as kept.
            if (snapshot.get("available") or {}).get("states"):
                findings_store.wake_worse(snapshot.get("states") or {}, started)
                for woke in findings_store.wake_returned(
                        snapshot.get("states") or {}, started):
                    if woke.get("source") == findings_store.MORPH_SOURCE:
                        morph_bridge.note_ended(
                            str(woke.get("morph_key") or ""), "kept")
            cleared = findings_store.clear_resolved(
                ran_sources,
                {findings_store.normalize(f["text"]) for f in found})
            for source in over:
                cleared = cleared + findings_store.clear_source(source)
            # And the chores these checks filed: one put right closes itself.
            try:
                chore_clear.after_pass(result, snapshot, started)
            except Exception as exc:  # noqa: BLE001 — never the pass
                log.warning("could not judge the To Do chores: %s", exc)
            # And a Resident case about a device that came back: the states
            # this pass already read, never a fetch of its own, and only
            # when the read answered (an empty map clears nothing).
            if (snapshot.get("available") or {}).get("states"):
                cleared = cleared + findings_store.clear_returned(
                    snapshot.get("states") or {}, started)
                # A remembered figure for a setting that reads otherwise now
                # is marked out of date for every run told it.
                look_context_area._mark_stale_settings(snapshot.get("states") or {})
                # And the registry, so a device gone from Home Assistant is
                # said to be gone rather than down (#789).
                if (snapshot.get("available") or {}).get("registry"):
                    findings_store.seed_registry(snapshot.get("entities") or [])
            # And the other store, which nothing renders. Rows from a check
            # being trialled go here instead — a separate file rather than
            # a status, because `add_many` dedupes across every status and
            # a shadow row that suppressed a real report would silence the
            # analyst about a problem on the say-so of a rule nobody has
            # agreed to yet.
            shadow_rows = result.get("shadow") or []
            hidden = shadow_findings.add_many(shadow_rows, started)
            shadow_findings.clear_resolved(
                ran_sources,
                {findings_store.normalize(f["text"]) for f in shadow_rows})
            shadow_findings.prune(started)
            replies_area._note_pass_decisions(result, created)
            replies_area._note_coverage(result, snapshot, started)
            return created, refreshed, cleared, {
                "created": len(hidden), "found": len(shadow_rows)}

        created, refreshed, cleared, shadow_counts = await asyncio.to_thread(apply)
        await signals_in_area._announce_direct(created)
        signals_in_area._note_watches(snapshot, started)
        await signals_in_area._say_worse(snapshot, created)
        # Between filing and surfacing: the Resident. What this pass hands
        # over is SIGNALS — its own rows, the overrides it mined, the
        # readings outside their band that no rule filed anything about
        # (that a pass happened is only counted) — and the first look is
        # what decides which of them anybody is told. Handed over rather
        # than awaited, because a look runs on its own five-second tick and
        # a pass that waited on one would be a checks pass whose duration
        # is a Claude run's (`h_baselines_run`'s clock).
        # Two counts, and they were one variable: the signals handed to the
        # Resident, and the proposals the producers below file. The second
        # overwrote the first, so the summary reported the proposal total
        # as both `offered` and `proposed` and the hand-off was never seen.
        try:
            handed = signals_in_area._offer_findings(signals_in_area._for_a_look(created), started)
            # A step a card asked for that the history shows was taken, and
            # the card still open: judged again (#2042).
            if (snapshot.get("available") or {}).get("states"):
                try:
                    handed += await look_context_area._asked_steps(
                        snapshot.get("states") or {}, started)
                except Exception as exc:  # noqa: BLE001 — never the pass
                    log.debug("could not read the steps cards asked for: %s",
                              exc)
            handed += await signals_in_area._offer_overrides(snapshot, started)
            handed += signals_in_area._measurement_signals(snapshot, started)
            # The pass itself, as a moment, only when it filed something:
            # counted, never looked at (`signals.SETTLED_KINDS`).
            if created:
                signals_in_area._resident_offer(signals.from_time(
                    f"checks pass ({reason})", started,
                    text=f"a house-checks pass ran and filed {len(created)} "
                         "row(s)"))
        except Exception as exc:  # noqa: BLE001 — the findings are filed
            # either way; a hand-off that fell over must not also take out
            # the pass that found them.
            log.warning("could not hand this pass's signals over: %s", exc)
            handed = 0
        surfaced: list[dict] = []
        triaged = await asyncio.to_thread(
            findings_store.statuses, [f["ts"] for f in created])
        # After the findings, and outside them. A proposal is not a
        # finding: different store, different tab, and a habit miner
        # that could fail this pass would cost a house its list of what
        # is broken to make an offer nobody asked for.
        try:
            proposed = await offers_area._offer_routines(started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not offer routines: %s", exc)
            proposed = 0
        # And the other producer: the automation brAIn would write for a
        # night nobody wants. Same store, same tab, same refusal to
        # enable anything on its own.
        try:
            proposed += await offers_area._offer_playbooks(snapshot, started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not offer playbooks: %s", exc)
        # And the third: the condition an automation somebody keeps
        # undoing does not have. The finding already reports the fight;
        # this is the change that ends it.
        try:
            proposed += await offers_area._offer_conditions(snapshot, started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not offer conditions: %s", exc)
        # And a habit that belongs in a routine already running then
        # (#1907): an edit of that automation, offered like a condition.
        try:
            proposed += await offers_area._offer_routine_joins(snapshot, started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not offer routine additions: %s", exc)
        # And the fourth: the schedule that walks a room through the four
        # scenes it now has. Only once they really exist — a schedule
        # naming a scene that is not there errors at 07:00 every morning.
        try:
            proposed += await offers_area._offer_scene_schedule(snapshot, started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not offer a scene schedule: %s", exc)
        # And the fifth producer, which is not a proposal at all: the
        # card brAIn writes the day one of its own measurements first has
        # an answer. Here rather than in the nightly build because the
        # build writes the stores and this reads them, and a producer
        # that could fail must not cost a house its list of what is
        # broken.
        try:
            made = await learning_area._offer_milestones(
                started, snapshot.get("states") or {})
        except Exception as exc:  # noqa: BLE001
            log.warning("could not evaluate the milestones: %s", exc)
            made = 0
        # And the other half of the same lifecycle: a trial that nothing
        # evaluates is a status with no report behind it.
        try:
            graded = await offers_area._evaluate_trials(started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not evaluate trials: %s", exc)
            graded = 0
        # And the one-offs: whether the thing somebody was waiting for has
        # happened. Nothing is removed here — a card says it fired and
        # offers to take it out, because an automation that vanished from
        # somebody's file while they were not looking is a file they
        # cannot trust.
        try:
            fired = await offers_area._poll_intents(started)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not check the armed one-offs: %s", exc)
            fired = 0
        summary = {
            "reason": reason,
            "started_at": int(started),
            "finished_at": int(time.time()),
            "duration_s": round(time.time() - started, 1),
            "ran": result["ran"],
            "skipped": result["skipped"],
            "errors": result["errors"],
            "per_check": result["per_check"],
            "found": len(result["findings"]),
            "created": created,
            # What this pass handed the Resident, and what became of its
            # own rows. They are different questions: a signal is offered
            # and a row is judged minutes later by a look that is also
            # reading the study inbox and the event stream, so a pass that
            # filed nine and shows `waiting: 9` is a pass whose rows have
            # not been looked at YET rather than one nothing came back for.
            "offered": handed,
            "surfaced": len(surfaced),
            "held": len([t for t, st in triaged.items() if st == "held"]),
            "waiting": len([t for t, st in triaged.items()
                            if st == "triaging"]),
            "refreshed": refreshed,
            "cleared": cleared,
            "proposed": proposed,
            "milestones": made,
            "trials_evaluated": graded,
            "intents_fired": fired,
            # Filed where nobody will see them, on purpose. The count is
            # the only thing that says a trialled check is running at all.
            "shadow": shadow_counts,
            "snapshot_errors": snapshot.get("errors") or {},
            # Which of those asked Home Assistant Core: when Core itself
            # did not answer, every one of them is that outage
            # (`reports.faults` says it once).
            "snapshot_core_failed": snapshot.get("core_failed") or [],
            # Every look nobody answered, a read or a check, by when it was
            # asked: what the development loop files only once it lasts.
            "no_answer": {**(snapshot.get("no_answer") or {}),
                          **dict.fromkeys(result["unlooked"], started)},
        }
        journal.record(
            "checks", "ok" if not result["errors"] else "error",
            duration_s=summary["duration_s"],
            error="; ".join(f"{k}: {v}" for k, v in result["errors"].items()),
            extra={"ran": len(result["ran"]), "found": summary["found"],
                   "created": len(created), "cleared": len(cleared)})
        log.info("house checks (%s): %d ran, %d found, %d new, %d refreshed, "
                 "%d cleared%s", reason, len(result["ran"]), summary["found"],
                 len(created), refreshed, len(cleared),
                 (" — skipped " + ", ".join(result["skipped"]))
                 if result["skipped"] else "")
    except Exception as exc:  # noqa: BLE001 — a bad pass must not take the loop down
        log.warning("house checks failed: %s", exc)
        journal.record("checks", "error", error=str(exc))
        summary = {"reason": reason, "started_at": int(started),
                   "finished_at": int(time.time()), "error": str(exc)[:300],
                   "ran": [], "created": [], "cleared": [], "refreshed": 0,
                   "skipped": {}, "errors": {}, "per_check": {}, "found": 0,
                   "milestones": 0,
                   "shadow": {"created": 0, "found": 0},
                   "snapshot_errors": {}}
    finally:
        CHECKS_STATE["running"] = False
    CHECKS_STATE["last"] = summary
    await asyncio.to_thread(status_area._note_first_look)
    await asyncio.to_thread(diagnostics_area.publish_diagnostics)
    return summary


# After an update, a second checks pass a while after the restart. The
# pass the restart owes runs at CHECKS_FIRST_DELAY_S, while Home Assistant
# and the add-ons it restarted alongside may still be coming back, and the
# next scheduled one is hours away — so a device that was briefly missing
# during the update sat on Today as a finding until then. This pass is
# what clears it (`clear_resolved`, and `clear_returned` for brAIn's own
# cases). Keyed on the release, kept on disk, and recorded only once it
# ran, so a restart between the two does not lose it.
UPDATE_RECHECK_S = 15 * 60
UPDATE_VERSION_KEY = "checks_after_update_version"
UPDATE_STATE: dict = {"started_at": time.time(), "done": False}


async def _update_recheck(now: float | None = None) -> bool:
    """Run the after-update checks pass when one is owed. True when it ran.

    Owed when this release differs from the one the last such pass was
    recorded under (a first install too: an extra free pass costs
    nothing, and a house updating from before this existed reads the
    same way). The house checks' own schedule set to 0 is respected: it
    means nothing runs them on its own."""
    now = time.time() if now is None else now
    if UPDATE_STATE["done"]:
        return False
    last = await asyncio.to_thread(schedule_store.get_text, UPDATE_VERSION_KEY)
    if last == ADDON_VERSION:
        UPDATE_STATE["done"] = True
        return False
    if eff_checks_interval_hours() <= 0:
        await asyncio.to_thread(schedule_store.set_text, UPDATE_VERSION_KEY,
                                ADDON_VERSION)
        UPDATE_STATE["done"] = True
        return False
    if now - UPDATE_STATE["started_at"] < UPDATE_RECHECK_S or CHECKS_STATE["running"]:
        return False
    await run_checks("update")
    await asyncio.to_thread(schedule_store.set_text, UPDATE_VERSION_KEY,
                            ADDON_VERSION)
    UPDATE_STATE["done"] = True
    log.info("house checks re-run after the update from %s to %s", last,
             ADDON_VERSION)
    return True


async def _checks_loop() -> None:
    """Run the checks on the option's interval, and keep the diagnostics
    mirror fresh in between.

    The first pass waits for the panel to settle rather than racing the
    startup sequence for the recorder. After that the loop ticks every
    few minutes and asks whether a pass is due, so a manual run resets the
    clock and a Configuration-tab edit to the interval lands without a
    restart. An interval of 0 is "not on a timer": `brain check` and the
    tab's button still run one.
    """
    await asyncio.sleep(CHECKS_FIRST_DELAY_S)
    while True:
        # The scheduler writes this every minute. Written here too, so its
        # stopping is what Home Assistant hears rather than "unknown".
        await asyncio.to_thread(status_area.publish_status)
        try:
            # This start came up (`devloop/canary.py`). Before the pass, not
            # after it: a first pass takes minutes, and a restart during it
            # is no fault of the release.
            await asyncio.to_thread(devloop.canary.note_ready)
            hours = eff_checks_interval_hours()
            last = CHECKS_STATE["last"]
            due = hours > 0 and (
                not last or time.time() - last.get("finished_at", 0) >= hours * 3600)
            if due and not CHECKS_STATE["running"]:
                await run_checks("schedule")
            elif await _update_recheck():
                pass
            else:
                await diagnostics_area.publish_if_due()
            # What the open question about an old mute says is still so.
            await asyncio.to_thread(notify_learn_area.said_now)
            # A rule the scorecard says is wrong here, offered for muting:
            # deterministic and free, so it rides this loop on its own stamp.
            if time.time() - schedule_store.get(notify_learn_area.MUTE_OFFER_KEY) >= notify_learn_area.MUTE_OFFER_EVERY_S:
                schedule_store.set(notify_learn_area.MUTE_OFFER_KEY, time.time())
                await notify_learn_area._mute_offer_pass(time.time())
                # A voice the household chose, found in memory while
                # brAIn's stored voice is another (1534): free, the same
                # stamp.
                await asyncio.to_thread(notify_learn_area._voice_choice_pass)
                # And what the household chose against brAIn's own files
                # (#1679): one finding, never a write of its own.
                await asyncio.to_thread(notify_learn_area._disagreement_pass)
        except Exception as exc:  # noqa: BLE001 — never let this kill the loop
            # Warning, not debug: a pass that fails every tick is the house
            # checks stopping, and debug is a level nobody runs at.
            log.warning("checks loop: %s", exc)
        _beat("checks")
        await asyncio.sleep(CHECKS_TICK_S)


# Nightly. A baseline describes weeks, so measuring it more often buys
# nothing and costs a statistics query over every numeric sensor in the
# house; measuring it less often lets it describe a house that has
# changed. `base.stale` is what reports this loop having stopped.
BASELINE_INTERVAL_S = 24 * 3600
BASELINE_FIRST_DELAY_S = 300
BASELINE_STATE: dict = {"running": False, "starting": False, "last": None}


def _no_answer(exc: BaseException) -> dict:
    """The journal's mark for a measurement Home Assistant did not answer
    (by the error's type), as against one that went wrong: brAIn asks again
    within the hour, so the development loop files it only once it lasts."""
    import ha_data
    return {"no_answer": True} if isinstance(exc, ha_data.UNANSWERED) else {}


async def build_baselines(reason: str = "schedule") -> dict:
    """Measure what is normal in this house, and write the stores.

    Separate from the checks pass on purpose: this reads hourly
    statistics for a month over every numeric sensor, which is minutes of
    recorder work, and the answer changes over weeks. The checks pass
    only ever *reads* what this leaves.

    Four builders, four try blocks. They used to share one, so a thermal
    fit that raised threw away the baselines, closures and appliances
    measured a minute before it — three good stores unwritten over one
    bad one. Each is now its own attempt, the summary says which measured
    and which did not (`builders`), and a builder that refused to
    overwrite its store (`error` in its payload, see `baselines.refused`)
    is reported as a failure of that builder and nothing else.
    """
    if BASELINE_STATE["running"]:
        return {"error": "a baseline pass is already running",
                **(BASELINE_STATE["last"] or {})}
    BASELINE_STATE["running"] = True
    started = time.time()
    builders: dict[str, dict] = {}
    payload: dict = {}
    shut: dict = {}
    machines: dict = {}
    rooms: dict = {}

    def _done(name: str, result: dict) -> dict:
        err = str(result.get("error") or "")[:300]
        builders[name] = {"ok": not err, "error": err}
        if err:
            log.warning("baseline pass: %s did not measure: %s", name, err)
            # `baselines.refused`: the fetch got no answer.
            journal.record("baselines", "error", error=err,
                           extra={"builder": name, "no_answer": True})
        return result

    def _failed(name: str, exc: BaseException) -> None:
        err = str(exc)[:300]
        builders[name] = {"ok": False, "error": err}
        log.warning("baseline pass: %s failed: %s", name, exc)
        journal.record("baselines", "error", error=err,
                       extra={"builder": name, **_no_answer(exc)})

    try:
        import aiohttp

        import ha_data  # deferred so the module loads without aiohttp in tests
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states", timeout=60)
            by_id = {s["entity_id"]: s for s in (states or [])
                     if isinstance(s, dict) and s.get("entity_id")}
            # The registries, once, before any builder: the baselines read
            # the entity registry to keep diagnostic and config sensors off
            # the cap, and thermal needs all three. A registry that did not
            # answer costs the baselines that one filter and costs thermal
            # its whole pass — see thermal's block below.
            areas = devices = ents = None
            registry_error = ""
            try:
                areas, devices, ents = await ha_data._ws_commands(session, [
                    {"type": "config/area_registry/list"},
                    {"type": "config/device_registry/list"},
                    {"type": "config/entity_registry/list"}])
            except Exception as exc:  # noqa: BLE001 — a fetch, not the pass
                registry_error = str(exc)[:200]
                log.info("baseline pass: the registries did not answer: %s",
                         exc)
            try:
                payload = _done("baselines", await baselines.build(
                    session, by_id, started,
                    entities=ents if isinstance(ents, list) else None,
                    ranges=checks.devices, machines=checks.chores,
                    house=House({
                        "states": by_id,
                        "entities": ents if isinstance(ents, list) else [],
                        "devices": devices if isinstance(devices, list)
                        else []})))
            except Exception as exc:  # noqa: BLE001 — one builder, not the pass
                _failed("baselines", exc)
            # The same pass, because it is the same claim about the same
            # house over the same month — and it has already paid for the
            # one /states fetch both halves need.
            try:
                shut = _done("closures",
                             await closures.build(session, by_id, started))
            except Exception as exc:  # noqa: BLE001
                _failed("closures", exc)
            # And the third: one /states fetch, three measurements of the
            # same house over the same nights. This one reads FIVE-MINUTE
            # statistics rather than hourly ones, because a dishwasher's
            # dry phase is twenty minutes and an hour cannot see it —
            # which is more rows per entity than the baselines read, and
            # is bounded by asking only power sensors and only ten days.
            try:
                machines = _done("appliances", await appliances.build(
                    session, by_id, started,
                    entities=ents if isinstance(ents, list) else None,
                    devices=devices if isinstance(devices, list) else None))
            except Exception as exc:  # noqa: BLE001
                _failed("appliances", exc)
            # And the fourth. This one needs the registries as well as the
            # states — a room has to be nameable before it is worth
            # measuring, and "which thermometer is outdoors" is largely
            # "the one in no area at all". A registry that did not answer
            # is a skipped builder, never `areas or []`: with no areas
            # every room is unnameable and the store would be written as
            # a house with no rooms in it.
            try:
                if ents is None or areas is None:
                    raise ha_data.NoAnswer(
                        "the registries did not answer — the thermal store "
                        "was left as it was"
                        + (f" ({registry_error})" if registry_error else ""))
                rooms = _done("thermal", await thermal.build(
                    session, by_id,
                    {"areas": areas, "devices": devices or [],
                     "entities": ents}, started))
            except Exception as exc:  # noqa: BLE001
                _failed("thermal", exc)
        errors = [f"{name}: {b['error']}" for name, b in builders.items()
                  if not b["ok"]]
        summary = {"reason": reason, "started_at": int(started),
                   "finished_at": int(time.time()),
                   "duration_s": round(time.time() - started, 1),
                   "measured": len(payload.get("entities") or {}),
                   "asked": payload.get("asked", 0),
                   "closures": len(shut.get("entities") or {}),
                   "appliances": len(machines.get("entities") or {}),
                   "rooms": len(rooms.get("rooms") or {}),
                   "tz": payload.get("tz", ""),
                   "builders": builders,
                   "error": "; ".join(errors)[:300]}
        if builders.get("baselines", {}).get("ok"):
            journal.record("baselines", "ok", duration_s=summary["duration_s"],
                           extra={"measured": summary["measured"],
                                  "asked": summary["asked"]})
    except Exception as exc:  # noqa: BLE001 — a bad pass must not take the loop down
        log.warning("baseline pass failed: %s", exc)
        journal.record("baselines", "error", error=str(exc), extra=_no_answer(exc))
        summary = {"reason": reason, "started_at": int(started),
                   "finished_at": int(time.time()), "measured": 0, "asked": 0,
                   "closures": 0, "appliances": 0, "rooms": 0, "tz": "",
                   "builders": builders, "error": str(exc)[:300]}
    finally:
        BASELINE_STATE["running"] = False
    BASELINE_STATE["last"] = summary
    return summary


async def _baseline_loop() -> None:
    """Rebuild the baselines nightly, starting once the panel has settled."""
    await asyncio.sleep(BASELINE_FIRST_DELAY_S)
    while True:
        try:
            store = await asyncio.to_thread(baselines.load)
            age = baselines.age_days(store)
            # A store that has never been written has no age, and that is
            # the case this loop exists for: the first pass on a fresh
            # install, not a rebuild.
            if (age is None or age * 86400 >= BASELINE_INTERVAL_S) \
                    and not night_jobs.skipped("measure", time.time()):
                await build_baselines("schedule")
        except Exception as exc:  # noqa: BLE001
            log.warning("baseline loop: %s", exc)
        # The Resident's nightly grading rides the same hourly wake: it
        # decides for itself whether a day has passed, off its own state
        # file, so a baseline build that failed does not hold it back.
        await outcomes_area._outcomes_tick(time.time())
        # The nightly readers that understand the house rather than measure
        # it (`_understanding_tick`). Their own try: a reading that fell over
        # must not take the baselines' clock with it.
        try:
            await understanding_area._understanding_tick(time.time())
        except Exception as exc:  # noqa: BLE001
            log.debug("understanding tick: %s", exc)
        _beat("baselines")
        await asyncio.sleep(3600)
