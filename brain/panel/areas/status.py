"""The status payload, the status sensor's mirror, and the changelog."""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import re
import time
from pathlib import Path

from aiohttp import web

import addon_options
import answers as answers_mod
import atomic_write
import baselines
import brain_status
import cases
import deliveries
import devloop
import engine
import facts_store
import features
import findings_store
import header_brand
import health
import hypotheses
import journal
import last_message
import note_author
import numfmt
import ownership
import people
import personality
import prompt_store
import reports
import schedule_store
import self_care
import settings_store
import shell_link
import textclip
import tidy
import today as today_mod
import todo_store
import upgrades
import usage_store

import areas.account as account_area
import areas.card_runs as card_runs_area
import areas.cards as cards_area
import areas.chat_context as chat_context_area
import areas.checks as checks_area
import areas.jobs as jobs_area
import areas.knowledge as knowledge_area
import areas.loops as loops_area
import areas.look_context as look_context_area
import areas.notify as notify_area
import areas.schedule as schedule_area
import areas.voice as voice_area
from areas.options import (
    ADDON_VERSION, PERSON_ONLY, _consolidation_running, eff_history_days,
    eff_model, eff_refresh_hours, insights_enabled,
)
from areas.common import (
    _NAMES, _clock_style, _house_clock, _local_now, _read_json, person_only,
)
from areas.jobs import (
    AUTH_CHECK, CHECKS_STATE, JOBS, RESIDENT_STATE, RESTART_MARKER_FILE,
    _insight_path, _integration_versions,
)

log = logging.getLogger("brain")


def _category_status(c: dict, insights: dict) -> dict:
    now = time.time()
    if c.get("user"):
        return {
            "id": c["id"],
            "title": c["title"],
            "icon": c["icon"],
            "description": c["description"],
            "generated_at": insights.get(c["id"]),
            "made_at": schedule_area._made_at(insights.get(c["id"])),
            "focus": c["focus"],
            "default_focus": c["focus"],
            "focus_overridden": False,
            "enabled": c.get("enabled", True),
            "refresh_hours": c.get("refresh_hours"),
            "schedule": c.get("schedule"),
            "next_due": schedule_area._next_due(c, _card_stamps(c["id"])[1]
                                  or insights.get(c["id"]) or "", now),
            "refresh_hold": schedule_area.REFRESH_HOLDS.get(c["id"]),
            "user": True,
            **({"clarify": c["clarify"]} if c.get("clarify") else {}),
            "job": {k: JOBS.get(c["id"], {}).get(k) for k in ("state", "error")},
        }
    eff = prompt_store.effective_category(c["id"]) or c
    return {
        "id": c["id"],
        "title": eff.get("title", c["title"]),
        "icon": eff.get("icon", c["icon"]),
        "default_title": c["title"],
        "default_icon": c["icon"],
        "description": c["description"],
        "generated_at": insights.get(c["id"]),
        "made_at": schedule_area._made_at(insights.get(c["id"])),
        "focus": eff.get("focus", c["focus"]),
        "default_focus": c["focus"],
        "focus_overridden": "focus" in eff.get("overridden", []),
        "renamed": bool({"title", "icon"} & set(eff.get("overridden", []))),
        "enabled": eff.get("enabled", True),
        "refresh_hours": eff.get("refresh_hours"),
        "schedule": eff.get("schedule"),
        # When the scheduler will come for this card — the readback of
        # _refresh_due, so the foot can say "next 7am" instead of leaving
        # "why did this stop updating" to the add-on log.
        "next_due": schedule_area._next_due(eff, _card_stamps(c["id"])[1]
                              or insights.get(c["id"]) or "", now),
        # Why the scheduler is waiting rather than when: with
        # `refresh_mode: changed` a card past its interval sits until
        # something it reads moves, and a `next_due` in the past would
        # keep promising a run that is not coming.
        "refresh_hold": schedule_area.REFRESH_HOLDS.get(c["id"]),
        "job": {k: JOBS.get(c["id"], {}).get(k) for k in ("state", "error")},
    }


# What brAIn did last and what it will do next, for the one poll every
# viewer already makes. Cached briefly because it reads four files and
# `/api/status` is a timer: none of these numbers moves inside twenty
# seconds, and a status poll that re-parses the run journal per viewer is
# the "refresh everything" button with a shorter interval.
TODAY_TTL_S = 20.0
_TODAY_CACHE: dict = {"at": 0.0, "state": None}


def _today_state(now: float | None = None) -> dict:
    """The last pass of each scheduled thing, and when the next one is due.

    Every number here is read from state that already exists — the checks
    summary, the baseline summary, the consolidator's marker, the reports
    directory and the run journal — because a second tally kept beside
    them would be a second answer to "did the checks run".
    """
    now = time.time() if now is None else now
    last = CHECKS_STATE["last"] or {}
    hours = checks_area.eff_checks_interval_hours()
    finished = int(last.get("finished_at") or 0)
    built = int((baselines.load() or {}).get("built_at") or 0)
    try:
        # Problems, not every file in the folder: a report somebody asked
        # for is not one (`reports.REQUESTED_KINDS`).
        recent = reports.problems_since(now - 86400)
    except Exception as exc:  # noqa: BLE001 — one number, not the payload
        log.debug("could not count reports: %s", exc)
        recent = 0
    return {
        "checks": {
            "last_at": finished or None,
            "ran": len(last.get("ran") or []),
            # A check that could not look did not find nothing, so the two
            # are counted apart here exactly as `clear_resolved` keeps them
            # apart: "12 ran, 3 skipped" and "15 ran" are different reports
            # of the same quiet house.
            "skipped": len(last.get("skipped") or {}),
            "errored": len(last.get("errors") or {}),
            "created": len(last.get("created") or []),
            "cleared": len(last.get("cleared") or []),
            # An interval of 0 is "not on a timer" — a date invented for
            # one would be a promise nothing is going to keep.
            "next_at": int(finished + hours * 3600)
            if finished and hours > 0 else None,
            "running": bool(CHECKS_STATE["running"]),
        },
        "baselines": {
            "built_at": built or None,
            "next_at": int(built + checks_area.BASELINE_INTERVAL_S) if built else None,
            "running": bool(checks_area.BASELINE_STATE["running"]),
            "error": str((checks_area.BASELINE_STATE["last"] or {}).get("error") or ""),
        },
        "memory": {
            "last_filed_at": knowledge_area._last_consolidated() or None,
            "waiting": knowledge_area._inbox_pending(),
            "running": _consolidation_running(),
        },
        "reports": {"since_yesterday": recent},
        # Claude runs in the last day — rows a model ran for, never the
        # checks passes and summary rows beside them (`journal.summary`'s
        # `claude_runs`). It is what tells a quiet add-on from a stopped
        # one; it once counted every journal line and said "518 runs" on a
        # day of a few hundred Claude runs, against a usage popover counting
        # something else again.
        "claude_runs_24h": journal.summary(24.0, now).get("claude_runs", 0),
    }


async def _today(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    if (_TODAY_CACHE["state"] is not None
            and now - float(_TODAY_CACHE["at"] or 0) < TODAY_TTL_S):
        return _TODAY_CACHE["state"]
    state = await asyncio.to_thread(_today_state, now)
    _TODAY_CACHE.update(at=now, state=state)
    return state


# `generated_at` per stored card, keyed on the file's own (mtime, size).
# `/api/status` is polled every few seconds by every viewer while a job
# runs, and it used to answer by JSON-parsing every stored card — up to
# 400 KB of HTML each — to read one timestamp out of each. A save rewrites
# the file and moves its mtime, which is the invalidation.
_GENERATED_AT_CACHE: dict[str, tuple[tuple[int, int], str | None, str]] = {}


def _card_stamps(card_id: str) -> tuple[str | None, str]:
    """`(generated_at, the stamp the scheduler counts from)` for one card."""
    path = _insight_path(card_id)
    try:
        st = path.stat()
    except OSError:
        _GENERATED_AT_CACHE.pop(card_id, None)
        return None, ""
    stamp = (st.st_mtime_ns, st.st_size)
    cached = _GENERATED_AT_CACHE.get(card_id)
    if cached is not None and cached[0] == stamp:
        return cached[1], cached[2]
    obj = _read_json(path)
    value = obj.get("generated_at") if obj else None
    due = card_runs_area._due_stamp(obj) if obj else ""
    _GENERATED_AT_CACHE[card_id] = (stamp, value, due)
    return value, due


def _generated_at(card_id: str) -> str | None:
    return _card_stamps(card_id)[0]


# The last health verdict the diagnostics payload computed, so the status
# line can say "degraded" without rebuilding that payload on every poll.
# Written wherever the payload is built (`publish_diagnostics` hourly and
# after every checks pass, `/api/diagnostics` on demand).
HEALTH_CACHE: dict = {"verdict": None, "at": 0.0}

# The integration's copy of the status line and the counts. Rewritten every
# scheduler tick (a minute), so `sensor.brain_status` and
# `binary_sensor.brain_needs_you` are never more than a minute behind the
# panel; the reader treats a file older than `STATUS_STALE_S` as the panel
# having stopped, which is `unknown`, never the last answer it gave.
STATUS_FILE = Path(os.environ.get(
    "BRAIN_STATUS_FILE", "/config/.brain/status.json"))
STATUS_STALE_S = 600


def _note_health(verdict) -> None:
    if isinstance(verdict, dict) and verdict.get("state"):
        HEALTH_CACHE.update(verdict=verdict, at=time.time())


def _health_now(integration: dict) -> dict | None:
    """The verdict every screen reads: the last one, with its loops and its
    pending restart read again (`health.refreshed`). In memory, because the
    status is polled."""
    return health.refreshed(HEALTH_CACHE.get("verdict"),
                            loops_area._loop_health(), integration)


def _brain_status(settings: dict | None = None, budget: dict | None = None,
                  auth=..., now: float | None = None) -> dict:
    """The status line: `brain_status.derive` over the panel's own state.

    One derivation for the panel's status line, `/api/status`, the status
    mirror and `sensor.brain_status`. Never raises.
    """
    now = time.time() if now is None else now
    try:
        if auth is ...:
            auth = engine.get_auth()
        settings = settings if settings is not None else settings_store.load()
        if budget is None:
            try:
                budget = usage_store.budget_state(settings)
            except Exception:  # noqa: BLE001 — no figure is no budget pause
                budget = {}
        versions = _integration_versions()
        restart_since = 0.0
        if versions.get("restart_pending"):
            try:
                restart_since = RESTART_MARKER_FILE.stat().st_mtime
            except OSError:
                restart_since = 0.0
        # The Resident's own last look. A routine checks pass is not a
        # look: read as one, a Resident held for hours said "last look 46
        # min ago" because a checks pass had just finished (#631).
        look = float(RESIDENT_STATE.get("last_look_at") or 0)
        style = _clock_style()

        def clock(ts: float) -> str:
            return _house_clock(ts, style)

        return brain_status.derive(
            signed_in=bool(auth),
            auth_state=str(AUTH_CHECK.get("state") or ""),
            auth_checked_at=float(AUTH_CHECK.get("checked_at") or 0),
            restart_pending=bool(versions.get("restart_pending")),
            restart_since=restart_since,
            auto_enabled=bool((settings or {}).get("auto_enabled", True)),
            rate_limit_until=float(schedule_area.RATE_LIMIT_STATE.get("until") or 0),
            budget=budget,
            health=_health_now(versions),
            last_look_at=look, now=now, clock=clock)
    except Exception as exc:  # noqa: BLE001 — a status line must not 500
        log.debug("status could not be composed: %s", exc)
        return brain_status.derive(signed_in=True, now=now)


# What `/api/upgrades` last read pending, so the queue count and the Today
# card agree about which assessed updates are waiting without a live Core
# read on every status poll. In memory: an empty cache after a restart
# counts no update card until Today's own fetch fills it, which is
# seconds, and over-counting a card nobody can see is the worse error.
UPGRADES_SEEN: dict = {"updates": [], "at": 0.0}


def _today_cards(now: float | None = None) -> dict:
    """The Today queue's two cards no store owns, as `{tidy, updates}`.

    `tidy` is the pending names-and-rooms table (or None), `updates` the
    assessed pending updates — each only while not snoozed or ignored on
    Today. Read off the stores the Upkeep section already reads, so the
    card and the count are one derivation. Never raises.
    """
    now = time.time() if now is None else now
    out: dict = {"tidy": None, "updates": []}
    try:
        hidden = today_mod.hidden(now)
    except Exception:  # noqa: BLE001 — nothing hidden shows the card
        hidden = {}
    try:
        data = tidy.load()
        proposal = data.get("proposal") or None
        if proposal and (proposal.get("rows") or []):
            key = today_mod.tidy_key(proposal)
            if key and key not in hidden:
                out["tidy"] = {"key": key, "proposal": proposal}
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the tidy store for Today: %s", exc)
    try:
        rows = upgrades.listing(list(UPGRADES_SEEN["updates"] or []))
        for row in rows:
            if not row.get("advice"):
                continue
            key = today_mod.update_key(row)
            if key and key not in hidden:
                out["updates"].append({"key": key, **row})
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the upgrade verdicts for Today: %s", exc)
    return out


def _routine_update(update: dict) -> bool:
    """An update brAIn has nothing to say about: its check could not tell
    (`upgrades` stores every answer it could not verify as `unknown`).
    Each of these is the same decision with nothing to weigh, so Today
    draws them as ONE entry listing the names and counts it once (#2078);
    a Wait or a checked Safe keeps its own card."""
    return ((update.get("advice") or {}).get("verdict") or "unknown") == "unknown"


def _queued(now: float | None = None) -> dict[str, list[dict]]:
    """THE queue, by kind: `{kind: [{id, title}]}` for every card that waits
    on a person. The cases (`cases.queued`), and Today's own cards: every
    update with something to say, the routine updates as one card, the
    pending names-and-rooms table and the restart Home Assistant owes.

    Every surface that says how much is waiting, or what, reads this one
    answer: the badge, `/api/status`, `/api/findings`, the two mirrors and
    the entities on them, and `get_findings`. A new kind of card is added
    here or it is counted nowhere."""
    out = cases.queued(now)
    cards = _today_cards(now)
    said = [u for u in cards["updates"] if not _routine_update(u)]
    routine = [u for u in cards["updates"] if _routine_update(u)]
    out["updates"] = [{"id": u["key"], "title": _update_words(u)} for u in said]
    if routine:
        out["updates"].append({
            "id": "updates:routine",
            "title": ", ".join(_update_words(u) for u in routine)})
    table = cards["tidy"]
    out["names_and_rooms"] = [] if not table else [{
        "id": table["key"],
        "title": f"{len(table['proposal']['rows'])} names or rooms to put right"}]
    out["restart"] = [] if not _integration_versions()["restart_pending"] else [{
        "id": "restart:integration",
        "title": "Restart Home Assistant to finish updating brAIn"}]
    return out


def _update_words(update: dict) -> str:
    return " ".join(str(update.get(k) or "") for k in ("title", "latest")).strip()


def _queue_parts(queued: dict[str, list[dict]]) -> dict[str, int]:
    """How many of each kind are waiting, without the kinds that have none.
    They add up to `_queue_count`."""
    return {kind: len(rows) for kind, rows in queued.items() if rows}


def _queue_count(now: float | None = None) -> int:
    """THE count: how many cards `_queued` holds."""
    return sum(_queue_parts(_queued(now)).values())


# Where each kind is answered, for a reader that has only words to go on.
_WAITS_UNDER = {"questions": "questions", "suggestions": "chores",
                "updates": "tidy", "names_and_rooms": "tidy", "restart": "tidy"}


def _also_waiting(queued: dict[str, list[dict]]) -> list[dict]:
    """What waits beside the findings: how many of each kind, what each one
    says and the heading on Needs you it is answered under."""
    return [{"kind": kind, "number": len(queued[kind]),
             "titles": [row["title"] for row in queued[kind]],
             "where": "Insights › Needs you, under "
                      f"“{answers_mod.GROUP_WORDS[group]}”"}
            for kind, group in _WAITS_UNDER.items() if queued.get(kind)]


# The findings mirror's `open` is this queue's count too, so the Open findings
# sensor and the panel's badge cannot be two answers (see `findings_store.
# QUEUE` for why the store is handed it rather than asking).
findings_store.QUEUE = _queued
# A model-written row in the house's own words (`findings_store.plain`): the
# names off the last checks pass (`_NAMES`, never a read of its own) and the
# house's zone, handed in because the store imports neither.
findings_store.DISPLAY_NAMES = lambda: _NAMES
findings_store.HOUSE_TZ = lambda: baselines.house_timezone()[0]
# Who brAIn is, the one stored answer a model's row reads (`personality.
# identity`), and brAIn's own upkeep as its own question (`self_care`).
findings_store.IDENTITY = personality.identity
findings_store.SELF_CARE = self_care.as_question
# The live reading of the entity a model's row is about, off the last
# checks pass (`_READINGS`, never a read of its own): a reminder is judged
# by its own sensor, not by the sentence (#1501).
findings_store.READING = lambda eid: look_context_area._READINGS.get(eid)


def _hypothesis_known_answer(text: str) -> bool:
    """Whether a guess is already settled by a fact a person stands behind
    or by the rooms the registry gives what it names (`hypotheses.
    known_answer`) — asked by `hypotheses.propose` before anything is
    filed, so no producer can float a question the house answers."""
    return hypotheses.known_answer(text, facts_store._load(), _NAMES)


hypotheses.KNOWN_ANSWER = _hypothesis_known_answer
# The to-do mirror hides a snoozed chore the way To Do does; the snoozes
# are the cases' sidecar, and `cases` reads `todo_store`, so the store is
# handed the reader rather than importing it.
todo_store.SNOOZED = lambda: cases.snoozes()
# The mirror's summary and description are the card's headline and line
# (`findings_store.todo_item_parts`).
todo_store.WORDS = findings_store.todo_item_parts


def _counts(now: float | None = None) -> dict:
    """The three numbers a person compares across screens, each from its
    one derivation: the queue (`_queued`, with its kinds as `queue_parts`,
    counted in the same breath so they add up to it), To Do
    (`todo_store`'s open items) and the facts (`facts_store.count`). A
    store that could not be read is None — "I could not look" — never 0."""
    out: dict = {"queue_count": None, "queue_parts": None}
    try:
        out["queue_parts"] = _queue_parts(_queued(now))
        out["queue_count"] = sum(out["queue_parts"].values())
    except Exception as exc:  # noqa: BLE001
        log.debug("could not count the queue: %s", exc)
    for key, fn in (("list_count", lambda: todo_store.counts()["shown"]),
                    ("facts_count", lambda: facts_store.count(now))):
        try:
            out[key] = int(fn())
        except Exception as exc:  # noqa: BLE001
            log.debug("could not count %s: %s", key, exc)
            out[key] = None
    return out


def _status_mirror_payload(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    status = _brain_status(now=now)
    # The page's line counts the minutes since the last look. Home Assistant
    # writes a database row each time an attribute moves, so its copy leaves
    # them out and has the look to the hour.
    if status.get("state") == "watching":
        status = {**status, "sentence": "Watching"}
    if status.get("last_look_at"):
        status = {**status,
                  "last_look_at": int(status["last_look_at"]) // 3600 * 3600}
    return {
        "generated_at": int(now),
        "stale_after_s": STATUS_STALE_S,
        "version": ADDON_VERSION,
        "status": status,
        **_counts(now),
        # Who hears each kind of message, for the `brain.notify` action.
        "notify": notify_area._published_kinds(),
    }


def publish_status() -> None:
    """Write the status line and the counts for the integration.

    Skipped on a dev checkout with no /config (the findings mirror's rule)
    and never raised: the mirror is derived, and a tick that could not
    write it is a sensor a minute staler, not a broken scheduler.
    """
    if not STATUS_FILE.parent.parent.exists():
        return
    try:
        payload = _status_mirror_payload()
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(STATUS_FILE, payload)
    except Exception as exc:  # noqa: BLE001
        log.debug("status mirror write failed: %s", exc)


def _status_payload() -> tuple[dict | None, dict]:
    """Everything `/api/status` reads off disk, in one call off the loop.

    The credential stores, the settings file, the usage files, every
    category definition, a timestamp per card and four stores for the
    badge — synchronous reads all, and on an SD card each one is time the
    event loop is not serving the chat's stream or the terminal proxy.
    """
    auth = engine.get_auth()
    cats = cards_area.all_categories()
    insights = {c["id"]: _generated_at(c["id"]) for c in cats}
    settings = settings_store.load()
    usage = schedule_area._usage_for_panel(settings)
    counts = _counts()
    return auth, {
        "settings": settings,
        "usage": usage,
        "model": eff_model() or "default",
        "refresh_hours": eff_refresh_hours(),
        "history_days": eff_history_days(),
        "categories": [_category_status(c, insights) for c in cats],
        # The badge: the queue's length, from its one derivation. The old
        # `findings_open` key carries the same number for a panel served
        # before the change, so no screen can show a second count.
        "findings_open": counts["queue_count"]
        if counts["queue_count"] is not None else cases.open_count(),
        **counts,
        "status": _brain_status(settings, usage, auth),
        # What is wrong with brAIn itself, off the verdict the status line
        # reads (`_health_now`), so Reports' folded line counts it as open
        # beside Needs you and never says "All quiet" over it (#2238).
        "faults_open": _faults_open(),
        "brief": _brief_link(),
        "push_failing": notify_area._push_failing_safe(),
        "first_look_done": _first_look_done(counts),
        # The version chip in the top bar: the integration Home Assistant
        # has loaded, and whether a restart is owed to load this release.
        "integration": _integration_versions(),
        # Whether the development loop is on, so a card or a reply that
        # says brAIn cannot do something can offer "Report to brAIn".
        "devloop": _devloop_on(),
        # ⚙ › Features, and the name the page calls brAIn by
        # (Personality on and a name set), for the bar and `speak`.
        "features": {**features.resolved(), "shell": shell_link.shell_fresh(),
                     "shell_url": "/" + shell_link.SHELL_URL},
        # The header's mark: the choice, the text, the picture's address.
        "header": header_brand.payload(settings),
        # "brAIn has questions about how to talk to you" (⚙ › Personality's
        # own), so Needs you can say so and open them (#2283).
        "personality_questions": voice_area._personality_questions(),
        # The house's clock ('12h' or '24h', '' when nothing says), so every
        # time the page writes is in the style its sentences are (#2282).
        "clock_style": numfmt.house_clock_style(),
    }


def _faults_open() -> int | None:
    """How many problems the health verdict holds now, or None before there
    is a verdict (nothing known yet is not nothing wrong). Not the restart,
    which is a card on Needs you and counted there. Never raises."""
    try:
        verdict = _health_now(_integration_versions())
    except Exception as exc:  # noqa: BLE001 — one number, not the payload
        log.debug("could not count brAIn's own problems: %s", exc)
        return None
    return None if verdict is None else sum(
        p.get("id") != "restart" for p in verdict["problems"])


def _devloop_on() -> bool:
    """The development loop's switch, for the panel. Never raises: a file
    that cannot be read is "off", which offers nothing."""
    try:
        return bool(devloop.enabled())
    except Exception:  # noqa: BLE001
        return False


FIRST_LOOK_KEY = "first_look_at"


def _brief_link(now: float | None = None) -> dict | None:
    """This morning's brief, for the "Read this morning's brief" link — or
    None when none was written today. ``sent_at`` is 0 for one that may not
    have reached the phone."""
    now = time.time() if now is None else now
    said = last_message.report(notify_area.BRIEF_STATE)
    written = said["written_at"]
    if not written or not said["text"].strip() \
            or _local_now(written).date() != _local_now(now).date():
        return None
    sent = said["last_sent"]
    return {"written_at": written, "sent_at": sent if sent >= written else 0,
            "text": said["text"].strip()}


def _first_look_done(counts: dict | None = None) -> bool:
    """Whether the first-run card on Today can go: brAIn has looked at the
    house at least once. A stamp written by the first checks pass or look
    and kept on disk, because both in-memory clocks are zero after every
    restart and a setup card over an established house's queue is the one
    wrong answer here. An install that has anything at all — a fact, a
    case waiting — has plainly been looked at."""
    try:
        if schedule_store.get(FIRST_LOOK_KEY):
            return True
    except Exception:  # noqa: BLE001
        pass
    if (CHECKS_STATE.get("last") or {}).get("finished_at"):
        return True
    if RESIDENT_STATE.get("last_look_at"):
        return True
    # A case, never the whole queue: every fresh install owes a restart,
    # which the queue counts before anything has been looked at.
    try:
        return bool((counts or {}).get("facts_count") or cases.queue_count())
    except Exception:  # noqa: BLE001
        return False


def _note_first_look(now: float | None = None) -> None:
    """Stamp the first look, once. Never raises."""
    try:
        if not schedule_store.get(FIRST_LOOK_KEY):
            schedule_store.set(FIRST_LOOK_KEY, time.time() if now is None else now)
    except Exception:  # noqa: BLE001
        pass


# A release heading in CHANGELOG.md: `## 2.18.10`.
_RELEASE_HEADING = re.compile(r"^##[ \t]+v?(\d+(?:\.\d+)*)[ \t]*$", re.M)


def changelog_sections(text: str) -> list[dict]:
    """The release notes cut at each `## x.y.z`, newest first.

    The file is written newest first; it is sorted anyway, by the version's
    numbers, because "since you last looked" is a comparison of versions
    and a file edited out of order must not make an old release look new.
    The preamble above the first heading is not a release and is dropped.
    """
    marks = list(_RELEASE_HEADING.finditer(text or ""))
    out = []
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[mark.end():end].strip("\n")
        out.append({"version": mark.group(1), "text": body})
    out.sort(key=lambda r: tuple(int(p) for p in r["version"].split(".")),
             reverse=True)
    return out


async def h_changelog(request: web.Request) -> web.Response:
    """What is new, for the dialog the version under the logo opens.

    Read from the Supervisor (`addon_options.changelog`) because the
    release notes are not in the image; a refusal is a sentence the panel
    shows beside the link to the published file, never an empty dialog
    that reads as "nothing changed"."""
    text, error = await addon_options.changelog()
    sections = changelog_sections(text) if text else []
    if text and not sections:
        error = "The release notes had no versions in them."
    return web.json_response({
        "version": ADDON_VERSION,
        "sections": sections,
        "error": error,
    })


# What `/api/status` reads off disk (`_status_payload`), held in memory and
# read again behind the answer (#1684). On a large house the read is slow,
# and every viewer polls it: a first paint waited on it and so did every
# poll. A copy younger than `STATUS_FRESH_S` is the answer; an
# older one up to `STATUS_STALE_MAX_S` is the answer too while a fresh one
# is read behind it, one read at a time; past that, or after anything
# somebody did (`status_fresh_middleware` marks every request that is not a
# read), the answer waits for a fresh read, so a press is never answered
# with what was true before it. `?fresh=1` asks for that too. The parts of
# the answer that live in memory (the sign-in check, the jobs, the queue)
# are read per request as before.
STATUS_FRESH_S = 3.0
STATUS_STALE_MAX_S = 600.0
_STATUS_CACHE: dict = {"at": 0.0, "value": None, "gen": 0, "held_gen": -1,
                       "task": None, "task_gen": -1}


def _status_invalidate() -> None:
    """Something changed: the next status answer waits for a fresh read."""
    _STATUS_CACHE["gen"] = int(_STATUS_CACHE.get("gen") or 0) + 1


async def _status_compute(gen: int):
    try:
        value = await asyncio.to_thread(_status_payload)
    except Exception as exc:
        # A read that failed ends the copy: the next request waits for a
        # fresh read and meets the error itself, as before the cache,
        # rather than being handed a picture that may be ten minutes old.
        # Said once per run of failures, not once per poll.
        _STATUS_CACHE.update(value=None, held_gen=-1)
        if not _STATUS_CACHE.get("failing"):
            _STATUS_CACHE["failing"] = True
            log.warning("the status read failed: %s", textclip.said(exc))
        raise
    if _STATUS_CACHE.pop("failing", False):
        log.info("the status read works again")
    if gen == _STATUS_CACHE["gen"]:
        _STATUS_CACHE.update(at=time.monotonic(), value=value, held_gen=gen)
    return value


def _status_task() -> asyncio.Future:
    """The read in flight for the current generation, started if none is."""
    gen = int(_STATUS_CACHE.get("gen") or 0)
    task = _STATUS_CACHE.get("task")
    if task is None or task.done() or _STATUS_CACHE.get("task_gen") != gen:
        task = asyncio.ensure_future(_status_compute(gen))
        # A read behind the answer that fails is logged, never left as an
        # unretrieved exception; the next poll reads again.
        # (`_status_compute` has already said it.)
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        _STATUS_CACHE.update(task=task, task_gen=gen)
    return task


async def _status_read(fresh: bool = False):
    """``(auth, read)`` for `/api/status`, from memory when it can be."""
    value = _STATUS_CACHE.get("value")
    held = value is not None and _STATUS_CACHE.get("held_gen") == _STATUS_CACHE["gen"]
    age = time.monotonic() - float(_STATUS_CACHE.get("at") or 0)
    if not fresh and held and age < STATUS_FRESH_S:
        return value
    if not fresh and held and age < STATUS_STALE_MAX_S:
        _status_task()
        return value
    return await asyncio.shield(_status_task())


# The press being answered, for the records that say who made it
# (`_mute_source`, `_note_by`): they are written several calls below the
# route, by helpers a phone's answer runs through too, and those have no
# request.
_PRESSED_BY: contextvars.ContextVar = contextvars.ContextVar(
    "brain_pressed_by", default=None)


def _presser_name() -> str:
    """The name of whoever made the press being answered, off the user the
    ingress proxy signs in: their person's, else the Home Assistant user's
    own; "" for one that came another way."""
    request = _PRESSED_BY.get()
    if request is None or not ownership.from_ingress(request):
        return ""
    pid = chat_context_area._viewer_person(request)
    try:
        name = ((people.load().get("people") or {}).get(pid) or {}).get("name")
    except Exception:  # noqa: BLE001 — unknown is an answer
        name = ""
    return " ".join(str(name or request.headers.get(
        "X-Remote-User-Display-Name") or request.headers.get(
        "X-Remote-User-Name") or "").split())[:60]


def _only_a_person() -> None:
    """`person_only` for a helper several calls below its route. An answer
    with no request came from a phone or a Home Assistant dialog: a person's."""
    request = _PRESSED_BY.get()
    if request is not None:
        person_only(request)


def _only_in_a_conversation() -> None:
    """The same for an answer a person also gives in words: from the page, or
    from a conversation somebody is having (`_reads_conversations`)."""
    request = _PRESSED_BY.get()
    if request is not None \
            and not chat_context_area._reads_conversations(request):
        raise web.HTTPForbidden(text=PERSON_ONLY)


def _note_by() -> str:
    """Who worded the reason given with the answer being taken
    (`note_author`). A person's page and phone send their own words; brAIn's
    scripts and connector reach the panel over loopback, so an answer from
    there is a run's own unless the caller says otherwise."""
    request = _PRESSED_BY.get()
    if request is None:
        return note_author.PERSON
    said = request.headers.get(note_author.HEADER)
    if said in note_author.KINDS:
        return said
    return (note_author.PERSON if ownership.from_ingress(request)
            else note_author.BRAIN)


@web.middleware
async def status_fresh_middleware(request: web.Request, handler):
    """Anything that is not a read may change what `/api/status` says, so
    the next answer waits for a fresh read (`_status_read`)."""
    reads = request.method in ("GET", "HEAD", "OPTIONS")
    if not reads:
        # A connection is one task, so this replaces its last press's.
        _PRESSED_BY.set(request)
    try:
        answer = await handler(request)
        if not reads and answer.status < 400:
            await _note_panel_answer(request)
        return answer
    finally:
        if not reads:
            _status_invalidate()


_FINDING_ROUTE = re.compile(r"/api/(?:finding/|case/f:)(\d{1,17})(?:/([a-z_]+))?")


async def _note_panel_answer(request: web.Request) -> None:
    """Somebody opened or acted on a finding in brAIn's page: a message sent
    about it was answered, there and not on the phone. Read off the route,
    so every press a card has or gets counts. Never raises."""
    said = _FINDING_ROUTE.match(request.path)
    if said is None or not ownership.from_ingress(request):
        return
    try:
        await asyncio.to_thread(deliveries.note_panel, int(said[1]),
                                said[2] or request.method.lower())
    except Exception as exc:  # noqa: BLE001 — accounting, never the press
        log.debug("could not note an answer given in the panel: %s", exc)


async def h_status(request: web.Request) -> web.Response:
    auth, read = await _status_read("fresh" in request.query)
    # Re-earn a verdict that has gone stale. Lazy on purpose — see
    # AUTH_RECHECK_S: this is the one path a person looking at the panel
    # already drives, so the cost lands where somebody is asking and
    # nowhere else. `start_auth_check` is the guard against the poll
    # spawning a second check over an unfinished one — and it stays on
    # the loop, because it flips its guard synchronously.
    if auth and account_area._auth_verdict_is_stale():
        account_area.start_auth_check(announce=False)
    settings = read["settings"]
    return web.json_response({
        "version": ADDON_VERSION,
        "clock_style": read.get("clock_style", ""),
        "personality_questions": read.get("personality_questions", ""),
        "authenticated": bool(auth),
        "auth_type": auth["type"] if auth else None,
        "auth_source": auth.get("source") if auth else None,
        "auth_check": AUTH_CHECK,
        "model": read["model"],
        "refresh_hours": read["refresh_hours"],
        "history_days": read["history_days"],
        "settings": settings,
        "usage": read["usage"],
        # Why auto-refresh is idle, when it is — the same gates the chips
        # and the pill's dot report, readable as one field.
        "auto": dict(schedule_area.AUTO_STATE),
        # `enable_insights` off hides the Insights tab (Proposals stays: the
        # checks pass fills it, and it is the one surface a proposal is on).
        "insights_enabled": insights_enabled(),
        "categories": read["categories"],
        # The Findings tab's badge: everything still waiting on a decision —
        # problems to settle and guesses to confirm, which are one list now.
        # Counted here rather than off _findings_payload() because /api/status
        # polls on a timer and open_count() reads raw entries without shaping
        # 200 findings to throw all but the length away.
        # What the badge counts, and it is the CASE count: one badge over
        # the four stores, because "how much is waiting on me" has one
        # answer and a second derivation in the panel is the one that
        # disagrees while somebody is looking. `cases.open_count` is that
        # derivation, and it spans the proposals and the accepted chores
        # the old sum did not.
        "findings_open": read["findings_open"],
        # One source for every count (`_counts`): the queue the badge
        # shows, To Do, and the facts House › What it knows totals.
        # None means the store could not be read, never zero.
        "queue_count": read["queue_count"],
        "list_count": read["list_count"],
        "facts_count": read["facts_count"],
        # The status line (`brain_status.derive`): {state, label,
        # sentence, since, back_at, last_look_at, stopped, also}. The status
        # mirror hands `sensor.brain_status` the same one without its minutes.
        "status": read["status"],
        # How many things are wrong with brAIn itself, or null before
        # anything is known.
        "faults_open": read["faults_open"],
        # "Read this morning's brief" on Today's status line, and whether
        # the first-run card may give way to the queue.
        "brief": read["brief"],
        # Alerts that stopped reaching the notify target (#1837), drawn at
        # the top of Today; null while the last send worked.
        "push_failing": read.get("push_failing"),
        "first_look_done": read["first_look_done"],
        # The version chip: `{loaded, required, restart_pending}`, read
        # off disk rather than off `status`, which a signed-out house
        # masks.
        "integration": read["integration"],
        "devloop": read["devloop"],
        "features": read["features"],
        "header": read["header"],
        # What brAIn did last and what it will do next. On the poll every
        # viewer already makes, because "is this thing working" is asked
        # of the top bar and not of a tab.
        "today": await _today(),
        # `question` lets the panel label an ad-hoc "Ask" card (and retry it)
        # while it's still generating, before any insight exists to read.
        # `prompt_chars`/`entities` are what the run is spending, carried so
        # a card can say it while the spinner is still turning.
        "jobs": {jid: {k: j.get(k) for k in
                       ("state", "error", "question", "prompt_chars", "entities",
                        "to_chat", "clarify", "unanswered")}
                 for jid, j in JOBS.items()},
        "queue_size": jobs_area.QUEUE.qsize(),
    })


def routes(app: web.Application) -> None:
    app.router.add_get("/api/status", h_status)
    app.router.add_get("/api/changelog", h_changelog)
