#!/usr/bin/env python3
"""
brAIn ingress panel — aiohttp API + static asset server.

Routes
------
GET  /                       — dashboard HTML
GET  /style.css, /app.js     — static assets
GET  /api/status             — auth state, categories, job states, settings, usage
GET  /api/changelog          — the release notes, read from the Supervisor, newest first
GET  /api/settings           — runtime settings + budget state + plans + the
                               add-on Configuration-tab defaults
PUT  /api/settings           — update {auto_enabled, plan, budget_percent,
                               refresh_hours, history_days, history_keep_runs,
                               history_keep_days, model, timeout_minutes}
                               (null = fall back to the add-on configuration)
GET  /api/insights           — all stored insights (with rendered HTML)
POST /api/generate           — queue generation {category} or {question}
GET  /api/auth               — every credential store, which one is in use,
                               and the last verdict (the ⚙ Claude account
                               section; not polled — read when it opens)
POST /api/auth/token         — save a pasted token / API key
POST /api/auth/logout        — forget the stored credential {shared: bool}
POST /api/auth/share         — publish it to /config for the other add-ons
POST /api/auth/unshare       — withdraw that copy
POST /api/auth/recheck       — verify the credential now, not at the next ageing
POST /api/auth/setup/start   — begin a guided sign-in {mode: account|token}
POST /api/auth/setup/code    — submit the pasted one-time code
GET  /api/auth/setup/status  — poll the guided flow
POST /api/auth/setup/cancel  — abort the guided flow
DELETE /api/insight/{id}     — delete a stored insight (custom cards)
PUT  /api/insight/{id}       — rename an ad-hoc Ask card {name, icon}
DELETE /api/card/{id}        — delete ANY card (shipped / user / ad-hoc): the
                               one the ✕ button calls
PUT  /api/card/{id}/tags     — replace a card's visible tags {tags: [...]}
GET  /api/findings           — the decision list: what brAIn thinks is broken,
                               plus the guesses it wants confirmed
POST /api/finding/{ts}/fix   — press Fix it: a READ-ONLY run works out what
                               it would change, and the steps come back on the
                               card. It changes nothing (see fixer.PLAN_SYSTEM)
POST /api/finding/{ts}/apply — yes, do exactly that: the one tool-enabled
                               Claude run, carrying the plan that was shown
POST /api/finding/{ts}/cancel — no: back to open, the plan kept on the row so
                               it can be read again without paying for it
POST /api/finding/{ts}/unfix — put back what the fix changed: every file it
                               journalled, reloaded; the service calls it made
                               are LISTED and never reversed (see unfix.py)
POST /api/finding/{ts}/wrong  — you've got this wrong / not a problem here,
                                optionally {note}: WHY, in your words, which
                                is handed to the analyst and the consolidator
                                rather than acted on literally
                                (/ignore is the old name for the same thing)
POST /api/finding/{ts}/todo  — it's real and you'll do it: off this list,
                                onto the to-do list, key settled so nothing
                                raises it again while it waits
POST /api/finding/{ts}/done  — you fixed it yourself
POST /api/finding/{ts}/ack   — you've read what brAIn's fix changed
                                (all three END it: memory line, then the
                                 row is deleted — see findings_store)
POST /api/finding/{ts}/reopen — put a pre-ledger dismissal back on the list
POST /api/finding/{ts}/snooze — remind me later; NOT a decision, so the
                                status is untouched and it comes back
POST /api/finding/{ts}/discuss — open it as a conversation in the chat
POST /api/findings/unsettle  — {key, keys?}: let brAIn raise an answered one again
DELETE /api/finding/{ts}     — Dismiss: off the list, nothing recorded (it can return)

GET  /api/todo               — the work you have accepted, open and done
POST /api/todo               — add one by hand
POST /api/todo/{id}/done     — done: the memory line the move did not write
POST /api/todo/{id}/reopen   — back on the list; the fact stays written
DELETE /api/todo/{id}        — off the list undone, and the problem back in
                                play if it came from a finding
POST /api/memory/consolidate — file the inbox into memory.md now
GET  /api/insight/{id}/history       — past runs of a category (no html)
GET  /api/insight/{id}/history/{ts}  — one stored past run in full
DELETE /api/insight/{id}/history/{ts} — remove one past run
GET  /api/prompts            — per-category prompt/override listing
PUT  /api/prompt/{id}        — set title/icon/focus/enabled/hidden/refresh_hours
DELETE /api/prompt/{id}      — reset a category to shipped defaults (also
                               un-hides it)
POST /api/user_category      — create a user-defined recurring insight
PUT  /api/user_category/{id} — edit a user-defined insight
DELETE /api/user_category/{id} — delete one (definition + insight + history)
GET  /api/insight/{id}/feedback      — standing feedback for a category
POST /api/insight/{id}/feedback      — add feedback (steers future runs)
DELETE /api/insight/{id}/feedback/{ts} — drop one feedback entry
GET  /api/card_info          — dashboard-card /local mirror paths; also (re)syncs
                               the mirror
POST /api/hypothesis/{ts}/confirm — yes, that's right: it becomes a memory line
POST /api/hypothesis/{ts}/reject  — no, optionally {note}: why it's wrong
                               (both answer with the Findings payload, because
                                that is the one list they are shown in)
GET  /api/knowledge          — the memory queue + hypotheses + shared memory.md
GET  /api/knowledge/house    — every measurement's own progress, in one payload
GET  /api/knowledge/house/{name}  — one measurement in full (rhythm, baselines,
                               thermal, closures, appliances, habits, energy)
POST /api/knowledge/fact     — teach a fact {text}; Claude merges it into memory.md
                               (its only home — never duplicated into the ledger)
PUT  /api/memory             — save a manual edit of the memory file {text}

Runs on 0.0.0.0:8099. The HA Supervisor proxies the ingress URL into
/api/hassio_ingress/<token>/...; we therefore use only relative links in the
HTML and let aiohttp serve at /. Generation jobs run through a single-worker
queue, and every Claude run the server starts — that worker's and every
other — takes a seat on the bounded, prioritised run queue (`run_queue`):
safety, then a person's press, then scheduled work, with one seat always
kept free of scheduled work. That queue, not the worker, is what keeps
the subscription's rate limit and the box's memory safe.

Dashboard cards are served by HA itself via a /local mirror: insight HTML is
copied to /config/www/brain/ (created on first use of the ▦ dialog,
kept in sync on save/delete), so Webpage cards are same-origin and work on
HTTP and HTTPS/Nabu Casa dashboards alike. File names embed a per-install
random token to keep the unauthenticated /local URLs unguessable.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time

from aiohttp import web

import addon_options
import areas
import browser_reaper
import chat_session
import conversations
import devloop.canary
import engine
import esphome
import eventbus
import features
import findings_store
import instructions
import journal
import minecraft_companion
import music_assistant
import notes_store
import people
import personality
import run_queue
import security
import situation
import terminal_proxy
import todo_store
import voice_mic
import areas.account as account_area
import areas.action_gate as action_gate_area
import areas.activity as activity_area
import areas.briefs as briefs_area
import areas.card_ideas as card_ideas_area
import areas.card_mirror as card_mirror_area
import areas.card_check as card_check_area
import areas.case_feed as case_feed_area
import areas.changes as changes_area
import areas.chat as chat_area
import areas.chat_context as chat_context_area
import areas.checks as checks_area
import areas.dashboards as dashboards_area
import areas.deep_review as deep_review_area
import areas.devloop_api as devloop_api_area
import areas.devloop_house as devloop_house_area
import areas.diagnostics as diagnostics_area
import areas.dispatch as dispatch_area
import areas.doctor_runs as doctor_runs_area
import areas.findings as findings_area
import areas.fixes as fixes_area
import areas.healing as healing_area
import areas.health_api as health_api_area
import areas.house_facts as house_facts_area
import areas.house_pages as house_pages_area
import areas.insights as insights_area
import areas.jobs as jobs_area
import areas.kept_replies as kept_replies_area
import areas.knowledge as knowledge_area
import areas.leave_out as leave_out_area
import areas.loops as loops_area
import areas.maintainer as maintainer_area
import areas.morph_feed as morph_feed_area
import areas.notes as notes_area
import areas.notify as notify_area
import areas.notify_learn as notify_learn_area
import areas.outcomes as outcomes_area
import areas.own_work as own_work_area
import areas.presence_loop as presence_loop_area
import areas.prompts as prompts_area
import areas.proposing as proposing_area
import areas.replies as replies_area
import areas.requests as requests_area
import areas.resident_cases as resident_cases_area
import areas.schedule as schedule_area
import areas.scheduled as scheduled_area
import areas.settings_api as settings_api_area
import areas.setup as setup_area
import areas.signals_in as signals_in_area
import areas.startup as startup_area
import areas.status as status_area
import areas.stop_watching as stop_watching_area
import areas.timed as timed_area
import areas.todo as todo_area
import areas.understanding as understanding_area
import areas.undo as undo_area
import areas.voice as voice_area
import areas.voice_backup as voice_backup_area
import areas.web as web_area
import areas.weekly as weekly_area
from areas.options import (
    ADDON_VERSION, BIND_HOST, BIND_PORT, INSIGHTS_DIR, QuietAccessLogger,
)
from areas.common import _refusal
from areas.jobs import (
    CHECKS_FIRST_DELAY_S, CHECKS_TICK_S, RESIDENT_FIRST_DELAY_S, RESIDENT_TICK_S,
    _journal_usage_listener, _rebind_queue, _rebind_resident_queue,
)

log = logging.getLogger("brain")

# In this order: `findings` and `case_feed` end with a pattern that would take
# another area's fixed path (`/api/finding/{ts}/{verb}`), so they come last.
AREAS_WITH_ROUTES = (
    web_area,
    startup_area,
    status_area,
    settings_api_area,
    insights_area,
    replies_area,
    knowledge_area,
    morph_feed_area,
    kept_replies_area,
    card_check_area,
    own_work_area,
    changes_area,
    house_facts_area,
    house_pages_area,
    doctor_runs_area,
    diagnostics_area,
    devloop_api_area,
    outcomes_area,
    understanding_area,
    notes_area,
    voice_backup_area,
    deep_review_area,
    activity_area,
    fixes_area,
    action_gate_area,
    undo_area,
    devloop_house_area,
    stop_watching_area,
    leave_out_area,
    proposing_area,
    timed_area,
    scheduled_area,
    todo_area,
    prompts_area,
    card_mirror_area,
    dashboards_area,
    setup_area,
    card_ideas_area,
    chat_context_area,
    account_area,
    health_api_area,
    chat_area,
    voice_area,
    presence_loop_area,
    dispatch_area,
    findings_area,
    case_feed_area,
)


# Every name an area holds can be read and replaced through this module, which
# is how the tests and the demo panels reach them (`areas.reach_through`).
areas.reach_through(sys.modules[__name__])


def make_app() -> web.Application:
    # 1 MiB: leaves room for a full memory-file edit (MAX_MEMORY_CHARS plus
    # JSON escaping) and for /api/memory/import, whose payload is a whole
    # export — the document plus every ledger. Everything else is far
    # smaller.
    app = web.Application(client_max_size=1024 * 1024,
                          middlewares=[startup_area.door_middleware, startup_area.crash_middleware,
                                       startup_area.starting_middleware,
                                       status_area.status_fresh_middleware])
    for area in AREAS_WITH_ROUTES:
        area.routes(app)

    # The terminal tab: /terminal/ is reverse-proxied through to ttyd
    # so the whole add-on lives behind one ingress port.
    terminal_proxy.setup(app, gate=chat_context_area._drive_gate)
    # The phone's microphone, for Claude Code's own /voice in the terminal.
    voice_mic.setup(app)
    # ESPHome devices: their YAML here, their builds on the dashboard.
    esphome.setup(app)
    # Music Assistant: players, providers, queues and settings, over its API.
    music_assistant.setup(app)
    # Home Assistant's own maintainer: tidy, upgrades, health, the book.
    maintainer_area._maint_routes(app)

    async def on_startup(app: web.Application) -> None:
        """What has to be true before the port is bound — and nothing else.

        aiohttp binds only after every ``on_startup`` returns, and this
        used to hold fifteen migrations, syncs and the event bus, so Home
        Assistant's ingress answered 502 for the whole of every start. Now
        only what a route cannot do without runs here; the rest is
        ``_startup_work``, a task started here and finished after the bind,
        while the starting gate (`starting_middleware`) holds requests that
        need it.
        """
        startup_area._STARTUP["done"] = asyncio.Event()
        startup_area._STARTUP["error"] = ""
        # Every failed run of any kind becomes one readable file: hooked on
        # the journal so a new run path is covered by having recorded itself.
        journal.on_record(schedule_area._journal_report_listener)
        # And every run that spent something tells the usage tracker, which
        # is asking on a 30-minute heartbeat rather than every 5 minutes.
        journal.on_record(_journal_usage_listener)
        # And a usage limit met by any run holds the scheduled cards.
        journal.on_record(schedule_area._journal_rate_listener)
        # And onto its house day, for what the limit cost in the week.
        journal.on_record(schedule_area._journal_limit_listener)
        schedule_area._restore_rate_pause()
        # The canary's heartbeat: every start, so a release that does not
        # stay up is a regression the cloud reverts (`devloop/canary.py`).
        await asyncio.to_thread(devloop.canary.note_start, ADDON_VERSION)
        # The work queue belongs to the loop the worker runs on, and it
        # is a module global — so the first loop to touch it owns it for
        # the life of the process. In the add-on that is one loop and one
        # app and the distinction never arises; anywhere that builds a
        # second app (a test, the demo panel) the second worker's very
        # first `get()` raises "bound to a different event loop" into a
        # task nobody awaits, which surfaces as an unraisable exception
        # in an unrelated teardown. Rebinding here costs one object and
        # keeps the queue an implementation detail of the running app.
        _rebind_queue()
        _rebind_resident_queue()
        # The panel's own four files, read into memory before the first
        # request rather than on it — off the loop, where every read of them
        # now happens.
        await asyncio.to_thread(web_area._warm_static)
        # Waiters from a loop that has gone (a test, a second app) can
        # never be woken; the run queue drops them, `_rebind_queue`'s rule.
        run_queue.QUEUE.reset()
        # The add-on's options decide every effective setting a route
        # answers with (and a pre-1.8 override is promoted into them), so
        # they are synced before the first request rather than after it.
        await schedule_area._options_sync()
        settings_api_area._publish_permission_mode()
        # The People profiles, from where an earlier version kept them.
        try:
            await asyncio.to_thread(people.adopt)
        except OSError as exc:
            log.error("the People profiles could not be moved: %s", exc)
        # The findings list, put right before any route reads or writes it.
        # Startup is the one moment we know nothing is in flight, so it is
        # the only place a fix orphaned by a restart can be told apart from
        # one that is genuinely still running — and a route acting on a row
        # first would be acting on that orphan.
        # A disk that will not read or write the list is no reason for the
        # panel not to start.
        try:
            orphaned = await asyncio.to_thread(
                findings_store.reconcile_running,
                "brAIn restarted while this fix was running, so it could not "
                "report what it did. Check the entity before trying again.")
            if orphaned:
                log.warning("%d fix run(s) were interrupted by a restart",
                            orphaned)
            # Dismissals made before the settled ledger existed live as rows
            # in a status the tab no longer shows; move them somewhere
            # visible.
            migrated = await asyncio.to_thread(findings_store.migrate_settled)
            if migrated:
                log.info("moved %d dismissed finding(s) into the settled "
                         "ledger", migrated)
            # One-time, marked on disk: fold one fault filed by several
            # cards, and give rows held under the old look one fresh look.
            repaired = await asyncio.to_thread(findings_store.migrate_folds)
            if repaired.get("folded") or repaired.get("retriaged"):
                log.info("findings repaired once: %d duplicate(s) folded, %d "
                         "held row(s) sent for a fresh look",
                         repaired["folded"], repaired["retriaged"])
        except OSError as exc:
            log.error("the findings list could not be put right: %s", exc)
        # The sign-in check is a task started here, not awaited: the status
        # route reports it, so it is "checking" from the first request.
        if engine.get_auth():
            account_area.start_auth_check()
        app["tasks"]["startup"] = asyncio.create_task(_startup_work(app))

    async def _startup_work(app: web.Application) -> None:
        try:
            await _startup_body(app)
        except Exception as exc:  # noqa: BLE001 — a start that failed half
            # way must still open the gate, or every route answers 503 for
            # ever; the fault is logged and carried by /api/ready.
            log.exception("brAIn's startup work failed")
            startup_area._STARTUP["error"] = _refusal(exc)
        finally:
            startup_area._STARTUP["done"].set()

    async def _startup_body(app: web.Application) -> None:
        # Every prompt's shipped text is captured before any override is put
        # in force, then the overrides, then the shipped copies are written
        # where Claude in the terminal can read them.
        await schedule_area._thread_to_the_end(instructions.apply_all)
        await schedule_area._thread_to_the_end(instructions.export_builtins)
        # A browser left over from before the restart (report #355).
        await schedule_area._thread_to_the_end(browser_reaper.maybe_reap)
        # ⚙ › Minecraft's "Default" models, written beside its settings for
        # the integration's listener (the thinking level may have moved).
        try:
            await schedule_area._thread_to_the_end(minecraft_companion.publish)
        except Exception:  # noqa: BLE001 — a game setting never holds the panel up
            log.debug("could not publish the Minecraft models", exc_info=True)
        # The household's personality used to live in Morph's own code;
        # read it out of Morph's copy ONCE, while brAIn has no file of its
        # own, before the terminal's prompt is written from it. Morph's
        # file is never written.
        moved = await schedule_area._thread_to_the_end(personality.migrate_from_morph)
        if moved:
            log.info("personality: %s", moved)
        # And an earlier import that kept only the top-level strings of
        # Morph's persona is read again, once, while nobody has edited it.
        repaired = await schedule_area._thread_to_the_end(personality.repair_from_morph)
        if repaired:
            log.info("personality: %s", repaired)
        # brAIn's four switches (⚙ › Features), decided once from what the
        # house already had and published for Morph's service, the
        # integration and the prompts below to read.
        await schedule_area._thread_to_the_end(features.ensure)
        # The household's earlier people notes, into the profiles the chat
        # is handed, without waiting for somebody to open Memory › People.
        await schedule_area._thread_to_the_end(chat_context_area._people_folder_import)
        await schedule_area._thread_to_the_end(voice_area._write_terminal_prompt)
        # A reply that was being read when brAIn stopped is kept, to be read
        # again by itself or by a press.
        await schedule_area._thread_to_the_end(kept_replies_area.after_restart)
        # Notes put in as a pile, before a note kept the day it was written.
        await schedule_area._thread_to_the_end(notes_store.date_older)
        # Republish the shared-volume mirror so the integration's findings
        # sensor reads the current list, not the one from the last change.
        await schedule_area._thread_to_the_end(findings_store.publish_state)
        # ...and the to-do mirror beside it, for the same reason: a boot
        # must not serve last week's list to the To-do app.
        await schedule_area._thread_to_the_end(todo_store.publish_state)
        # ...and the status line, so `sensor.brain_status` does not wait a
        # minute after a boot to stop reading as the panel being down.
        await schedule_area._thread_to_the_end(status_area.publish_status)
        # Background runs whose claim was lost sat among the person's own
        # conversations, and in the archive kept for them. Told apart once,
        # by brAIn's own shipped openers (marker-guarded).
        taken = await schedule_area._thread_to_the_end(
            conversations.take_out_machines, chat_session.WORK_DIR)
        if taken:
            log.info("took %d background run(s) out of your conversations", taken)
        # ...and what Morph sent before the listener claimed its tasks as
        # Morph's: filed as Automation or as the person's own (marker-guarded).
        morphs = await schedule_area._thread_to_the_end(
            conversations.relabel_morph, chat_session.WORK_DIR)
        if morphs:
            log.info("listed %d conversation(s) Morph started under Morph", morphs)
        await schedule_area._shell_sync()
        # Every long-lived loop is supervised: a done-callback says at
        # warning when one stops, and `/api/diagnostics` carries whether
        # each is alive and when the ones that beat last went round —
        # which `health.problems` reads. The stall windows are several of
        # each loop's own ticks, plus a pass's own length.
        app["tasks"]["worker"] = loops_area._supervise("worker", loops_area._worker())
        app["tasks"]["scheduler"] = loops_area._supervise("scheduler", schedule_area._scheduler(),
                                      stall_after_s=600)
        app["tasks"]["checks"] = loops_area._supervise("checks", checks_area._checks_loop(),
                                   stall_after_s=CHECKS_FIRST_DELAY_S + 3600)
        app["tasks"]["devloop"] = loops_area._supervise(
            "devloop", devloop_house_area._devloop_loop(),
            stall_after_s=loops_area._stall_after(CHECKS_FIRST_DELAY_S, CHECKS_TICK_S))
        app["tasks"]["baselines"] = loops_area._supervise("baselines", checks_area._baseline_loop(),
                                      stall_after_s=checks_area.BASELINE_FIRST_DELAY_S
                                      + 3 * 3600)
        app["tasks"]["notify_flush"] = loops_area._supervise(
            "notify_flush", healing_area._notify_flush_loop(),
            stall_after_s=loops_area._stall_after(notify_area.NOTIFY_FLUSH_FIRST_DELAY_S, notify_area.NOTIFY_FLUSH_POLL_S))
        app["tasks"]["brief"] = loops_area._supervise(
            "brief", briefs_area._brief_loop(),
            stall_after_s=loops_area._stall_after(notify_area.BRIEF_FIRST_DELAY_S, notify_area.BRIEF_POLL_S))
        app["tasks"]["evening"] = loops_area._supervise(
            "evening", healing_area._evening_loop(),
            stall_after_s=loops_area._stall_after(healing_area.EVENING_FIRST_DELAY_S, healing_area.EVENING_POLL_S))
        app["tasks"]["healing"] = loops_area._supervise(
            "healing", healing_area._heal_loop(),
            stall_after_s=loops_area._stall_after(healing_area.HEAL_FIRST_DELAY_S, healing_area.HEAL_POLL_S))
        app["tasks"]["weekly"] = loops_area._supervise(
            "weekly", weekly_area._weekly_loop(),
            stall_after_s=loops_area._stall_after(weekly_area.WEEKLY_FIRST_DELAY_S, weekly_area.WEEKLY_POLL_S))
        app["tasks"]["maintainer"] = loops_area._supervise(
            "maintainer", maintainer_area._maint_loop(),
            stall_after_s=loops_area._stall_after(maintainer_area.MAINT_FIRST_DELAY_S, maintainer_area.MAINT_POLL_S))
        app["tasks"]["requests"] = loops_area._supervise(
            "requests", requests_area._requests_loop(),
            stall_after_s=loops_area._stall_after(requests_area.REQUESTS_FIRST_DELAY_S, requests_area.REQUESTS_POLL_S))
        app["tasks"]["transcripts"] = loops_area._supervise(
            "transcripts", requests_area._transcripts_loop(),
            stall_after_s=loops_area._stall_after(requests_area.TRANSCRIPTS_FIRST_DELAY_S,
                                       requests_area.TRANSCRIPTS_POLL_S))
        # Morph's Ask line, and the two files it draws from (`_morph_loop`):
        # a glob of a folder nearly always empty, every second.
        app["tasks"]["morph"] = loops_area._supervise("morph", morph_feed_area._morph_loop(), stall_after_s=120)
        app["tasks"]["notify_learn"] = loops_area._supervise(
            "notify_learn", notify_learn_area._notify_learn_loop(),
            stall_after_s=loops_area._stall_after(dispatch_area.NOTIFY_LEARN_FIRST_DELAY_S,
                                       dispatch_area.NOTIFY_LEARN_POLL_S))
        # The presence loop (⚙ › Personality's "How it is growing"): idle
        # unless Personality and the Learning loop are both on.
        app["tasks"]["presence"] = loops_area._supervise(
            "presence", presence_loop_area._presence_loop(),
            stall_after_s=loops_area._stall_after(presence_loop_area.PRESENCE_FIRST_DELAY_S, presence_loop_area.PRESENCE_POLL_S))
        # The first thing in brAIn that is watched rather than polled, and
        # the loop that reads it. The bus files nothing and asks nothing —
        # its only output is a signal on the queue — and `_resident_loop`
        # is what decides whether any of it is worth anybody's attention.
        # On a machine that is not inside Home Assistant the bus says so
        # once and stays idle, which is what lets the panel come up on a
        # dev checkout at all.
        jobs_area.EVENT_BUS = eventbus.EventBus(
            signals_in_area._resident_offer, on_event=dispatch_area._on_bus_event,
            # Binary sensors a confident entity reading made safety
            # sensors. It can only add: a device class wins whatever this
            # says (`signals.RegistryContext.safety_class_of`).
            safety_roles=understanding_area._world_safety_roles)
        await jobs_area.EVENT_BUS.start()
        app["tasks"]["resident"] = loops_area._supervise(
            "resident", resident_cases_area._resident_loop(),
            stall_after_s=loops_area._stall_after(RESIDENT_FIRST_DELAY_S, RESIDENT_TICK_S))
        # What the house is doing now: a frame every few minutes, a cheap
        # sentence only when it moved.
        app["tasks"]["situation"] = loops_area._supervise(
            "situation", understanding_area._situation_loop(),
            stall_after_s=loops_area._stall_after(understanding_area.SITUATION_FIRST_DELAY_S,
                                       situation.REFRESH_S))
        # The follow-up looks at every applied fix, and the tripwire file
        # rewritten so a tripwire named in settings guards from boot.
        app["tasks"]["followups"] = loops_area._supervise(
            "followups", changes_area._followup_loop(),
            stall_after_s=loops_area._stall_after(0, changes_area.FOLLOWUP_TICK_S))
        app["tasks"]["timed"] = loops_area._supervise("timed", timed_area._timed_loop(), stall_after_s=120)
        app["tasks"]["house_tools"] = loops_area._supervise(
            "house_tools", diagnostics_area._house_tools_loop(),
            stall_after_s=loops_area._stall_after(diagnostics_area.HOUSE_TOOLS_FIRST_DELAY_S,
                                       diagnostics_area.HOUSE_TOOLS_POLL_S))
        try:
            await schedule_area._thread_to_the_end(security.publish)
        except Exception as exc:  # noqa: BLE001 — a guard that could not
            # be republished is a fault row, not a panel that will not start
            log.warning("could not publish the tripwire file: %s", exc)
        if addon_options.available():
            app["tasks"]["options"] = loops_area._supervise(
                "options", schedule_area._options_poller(),
                stall_after_s=loops_area._stall_after(0, schedule_area.OPTIONS_POLL_SECONDS))

    async def starting(app: web.Application) -> None:
        """`on_startup`, and a word about a stop that comes while it runs:
        aiohttp calls ``on_shutdown`` only for an app that finished it."""
        try:
            await on_startup(app)
        except asyncio.CancelledError:
            devloop.canary.note_stop(starting=True)
            raise

    async def on_shutdown(app: web.Application) -> None:
        # Somebody stopped this start, so it is no crash (`devloop/canary.py`).
        # aiohttp comes here too when it could not open the port, with that
        # error still under way, and that is one.
        if not isinstance(sys.exc_info()[1], Exception):
            devloop.canary.note_stop(starting=not startup_area.startup_ready()
                                     or bool(startup_area._STARTUP["error"]))
        chat_session.registry().end_streams()

    async def on_cleanup(app: web.Application) -> None:
        task = app["tasks"].get("startup")
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 — cancelled on the way out
                pass
        # The loops `_startup_body` started end with the app, the worker
        # first among them. Left running, a card a request had just queued
        # went on generating after the app was closed — collecting from
        # Home Assistant, resolving its host in an executor thread, filing
        # a problem report on the reports thread — while whoever closed the
        # app went on to its next step. In the suite that next step is a
        # test's teardown restoring `os.environ`, and glibc's setenv racing
        # a getaddrinfo's getenv in another thread is a segfault: the
        # xdist worker died "while running" test_proposal_accept's
        # ordinary-question test. Bounded, because a loop that swallowed
        # its cancellation must not hold the shutdown.
        loops = [t for name, t in app["tasks"].items()
                 if name != "startup" and t is not None and not t.done()]
        # Re-cancelled on a short tick until each is done: a cancel can be
        # turned into another exception on its way down
        # (`_cancel_requested`), and one that was is a loop back at its
        # wait with nothing pending to end it.
        deadline = time.monotonic() + loops_area.LOOP_STOP_WAIT_S
        while loops and time.monotonic() < deadline:
            for t in loops:
                t.cancel()
            await asyncio.wait(loops, timeout=loops_area.LOOP_RECANCEL_S)
            loops = [t for t in loops if not t.done()]
        # An update stops the panel here: what it counted since the last
        # tick goes into the day's totals first.
        await asyncio.to_thread(resident_cases_area._keep_counts)
        # The chat session is a child process of ours; leaving it running
        # after the panel goes down orphans a Claude that nothing will ever
        # read from again.
        await chat_session.registry().stop_all()
        if jobs_area.EVENT_BUS is not None:
            # Waited out rather than cancelled and forgotten: the pump is
            # inside `async with ws`, and dropping the task would close the
            # socket under a read that is still in it.
            await jobs_area.EVENT_BUS.stop()

    # The loops on_startup starts, by name. Made here, before the app is
    # frozen: a key set on a started app is aiohttp's DeprecationWarning,
    # once per loop per start, and an error in a later aiohttp.
    app["tasks"] = {}
    app.on_startup.append(starting)
    app.on_shutdown.append(on_shutdown)
    app.on_cleanup.append(on_cleanup)
    return app


if __name__ == "__main__":
    INSIGHTS_DIR.mkdir(parents=True, exist_ok=True)
    # Made now, before anything can ask: brain-terminal-start and the voice
    # pool read it from its file.
    chat_session.conversations_key()
    # The Supervisor gives an app ten seconds to stop. aiohttp's own wait for
    # open connections is sixty, and `on_cleanup` runs after it.
    web.run_app(make_app(), host=BIND_HOST, port=BIND_PORT, print=None,
                access_log_class=QuietAccessLogger, shutdown_timeout=3.0)
