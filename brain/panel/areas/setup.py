"""First-run setup and the notification settings."""
from __future__ import annotations

import asyncio
import logging
import re

from aiohttp import web

import addon_options
import engine
import intents
import notify_kinds
import notify_router
import onboarding
import prompt_store
import run_queue
import settings_store
import weekly

import areas.briefs as briefs_area
import areas.card_runs as card_runs_area
import areas.schedule as schedule_area
import areas.status as status_area
import areas.weekly as weekly_area
from areas.options import (
    ANALYST_MAX_TURNS, TIMEOUT_S, eff_history_days, eff_model,
)
from areas.common import (
    _claude, _exc_text, _findings_notify_target, _notify_route, _quiet_hours,
    _read_shared_memory, _record_usage, person_only,
)

log = logging.getLogger("brain")

# -- onboarding: learn the home, then propose cards worth having ------------

async def h_onboarding(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(onboarding.state))


async def _notify_services() -> list[dict]:
    """The notify services Home Assistant has registered, phones first.

    Asked of Core directly rather than through the checks snapshot: that
    one gathers the registries, the config files, a week of statistics
    and sixty days of battery means, and this needs one endpoint. The
    parsing is `onboarding.notify_candidates`', so there is one answer to
    "which of these can take a message".
    """
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    async with aiohttp.ClientSession() as session:
        raw = await ha_data._rest_get(session, "/services", timeout=20)
    names = set()
    for row in raw or []:
        domain = str((row or {}).get("domain") or "").lower()
        for name in ((row or {}).get("services") or {}):
            names.add(f"{domain}.{str(name).lower()}")
    return onboarding.notify_candidates(names)


async def h_onboarding_notify(request: web.Request) -> web.Response:
    """Step 0: where brAIn may speak, and the hours it may not.

    A house Core will not answer for gets an empty list and a reason
    rather than a 502 — the step is skippable and a first-run flow that
    cannot be got past over a notify service is worse than one with no
    notify service.
    """
    try:
        candidates = await _notify_services()
        error = ""
    except Exception as exc:  # noqa: BLE001 — report, don't 500
        log.info("could not list notify services: %s", exc)
        candidates, error = [], "Home Assistant did not answer"
    return web.json_response({
        "candidates": candidates, "error": error,
        **await asyncio.to_thread(onboarding.notify_state),
        # The hours in force, so saving this step does not blank the
        # add-on's own quiet hours with two boxes nobody filled in.
        **await asyncio.to_thread(_quiet_fields),
    })


def _quiet_fields() -> dict:
    start, end = _quiet_hours()
    return {"notify_quiet_start": None if start is None else str(start),
            "notify_quiet_end": None if end is None else str(end)}


async def _write_notify_options(changes: dict) -> bool:
    """Write notification choices to the add-on's own options.

    True when the Supervisor took them, and then the panel's fallback
    copies are cleared, so an old first-run answer cannot come back under
    an option somebody has emptied since.
    """
    if not addon_options.available():
        return False
    try:
        await addon_options.write(changes)
    except addon_options.OptionsError as exc:
        log.warning("could not write the notification options: %s", exc)
        return False
    stale = {k: None for k in changes if k in settings_store.NOTIFY_KEYS}
    if stale:
        await asyncio.to_thread(settings_store.save, stale)
    return True


_NOTIFY_SERVICE_RE = re.compile(r"^notify\.[a-z0-9_]{1,100}$")


def _notify_setup() -> dict:
    """Where and when brAIn notifies, as it stands."""
    service, _floor = _findings_notify_target()
    # The option takes a name with or without its domain; the picker's have it.
    if service and "." not in service:
        service = "notify." + service
    brief_on, _hour = briefs_area._brief_enabled()
    weekly_on, day = weekly_area._weekly_enabled()
    return {"service": service, **_quiet_fields(), "morning_brief": brief_on,
            "kinds": settings_store.load().get(notify_kinds.SETTING) or {},
            # Somewhere to send, whether that is the phone or only the table.
            "sends": any(_notify_route(k).phones for k in notify_kinds.KINDS),
            "info_sends": bool(_notify_route().phones),
            "weekly_report": weekly_on, "weekly_report_day": weekly.DAYS[day]}


async def h_notify_setup(request: web.Request) -> web.Response:
    """⚙ › Notifications: the phone, the quiet hours and the two messages
    brAIn sends on a schedule, with the services it could send to."""
    await addon_options.refresh()
    try:
        candidates, error = await _notify_services(), ""
    except Exception as exc:  # noqa: BLE001 — the stored choice still shows
        log.info("could not list notify services: %s", exc)
        candidates, error = [], "Home Assistant did not answer"
    return web.json_response({"candidates": candidates, "error": error,
                              **await asyncio.to_thread(_notify_setup)})


async def h_notify_setup_save(request: web.Request) -> web.Response:
    """Change any of them. Written to the add-on's own options, or refused:
    a switch that says "on" and was stored nowhere is worse than an error."""
    person_only(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected a JSON object")
    changes: dict = {}
    if "service" in body:
        service = str(body["service"] or "").strip()
        if service and not _NOTIFY_SERVICE_RE.match(service):
            raise web.HTTPBadRequest(text="that is not a notify service")
        changes["findings_notify_service"] = service
    for name in ("notify_quiet_start", "notify_quiet_end"):
        if name in body:
            value = str(body[name] if body[name] is not None else "").strip()
            if value and notify_router.parse_hour(value) is None:
                raise web.HTTPBadRequest(text="quiet hours must be a whole hour, 0-23")
            changes[name] = value
    for name in ("morning_brief", "weekly_report"):
        if name in body:
            if not isinstance(body[name], bool):
                raise web.HTTPBadRequest(text=f"{name} must be true or false")
            changes[name] = body[name]
    if "weekly_report_day" in body:
        if body["weekly_report_day"] not in weekly.DAYS:
            raise web.HTTPBadRequest(text="that is not a day of the week")
        changes["weekly_report_day"] = body["weekly_report_day"]
    if not changes:
        raise web.HTTPBadRequest(text="nothing to change")
    if not await _write_notify_options(changes):
        raise web.HTTPServiceUnavailable(
            text="Home Assistant did not take the change, so nothing was saved. "
                 "Try again in a moment.")
    await asyncio.to_thread(status_area.publish_status)
    return web.json_response(await asyncio.to_thread(_notify_setup))


async def h_onboarding_notify_save(request: web.Request) -> web.Response:
    person_only(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected a JSON object")
    try:
        saved = await asyncio.to_thread(
            onboarding.save_notify, body.get("service"),
            body.get("quiet_start"), body.get("quiet_end"), body.get("brief"))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc)) from exc
    # Skipping the step changes nothing; "No thanks" only clears the phone.
    if not body.get("skip"):
        changes: dict = {"findings_notify_service": saved["findings_notify_service"] or ""}
        if changes["findings_notify_service"]:
            changes.update(notify_quiet_start=saved["notify_quiet_start"] or "",
                           notify_quiet_end=saved["notify_quiet_end"] or "",
                           morning_brief=saved["morning_brief"])
        if await _write_notify_options(changes):
            saved["manual"] = []
    return web.json_response(saved)


async def h_onboarding_learn(request: web.Request) -> web.Response:
    """Queue the opening syllabus, and put one card up while it runs.

    The syllabus is five study sessions and takes the better part of
    half an hour, and for the whole of it the Insights tab said nothing
    at all — which on a first install is indistinguishable from an
    add-on that does not work. Home Overview runs in search mode off the
    orientation map, so it costs a small prompt and a few lookups rather
    than the whole house, and it is admitted to this home's card set at
    the same time: a card whose category `visible_categories` does not
    return is a file the dashboard skips, which is a Claude run spent on
    something nobody can see.
    """
    if not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first")
    result = await asyncio.to_thread(onboarding.start_learning)
    try:
        await asyncio.to_thread(onboarding.admit_first_card)
        result["first_card"] = onboarding.FIRST_CARD if schedule_area._enqueue(
            onboarding.FIRST_CARD, because="your first card") else ""
    except Exception as exc:  # noqa: BLE001 — the syllabus is the step
        log.warning("could not queue the first card: %s", exc)
        result["first_card"] = ""
    return web.json_response(result)


async def h_onboarding_recommend(request: web.Request) -> web.Response:
    """One searching pass over the memory document and a map of the home.

    `run_analyst` over the map, which is what every other analytical site
    in this file does and for the same measured reason: a map plus
    read-only tools costs a prompt of a couple of thousand characters
    where the snapshot posts a hundred thousand, and it can go and LOOK — which matters more here than anywhere, because
    the system prompt asks each proposal to cite what it found. A
    snapshot is capped at `MAX_ENTITIES`, so this pass was proposing the
    card set for whichever entities fitted under the cap and calling a
    house sparse when they did not, with no way to read the history that
    would have settled either question.

    Reading tools only, because it is an unattended run over somebody's
    house that is about to be handed a list to tick.

    The snapshot path stays as the FLOOR under it, `_search_run`'s
    arrangement and for its reason one step earlier in a person's day: a
    map that could not be collected, a run that ended on its turn cap, a
    reply that did not parse — none of those is a reason for the one
    screen between a fresh install and having any cards at all to dead-end
    on a 502. A fallback is logged, because a pass that keeps taking it is
    a pass worth reading the log about.
    """
    if not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first")

    import ha_data  # deferred so the module loads without aiohttp in tests

    memory = await asyncio.to_thread(_read_shared_memory)

    async def searching() -> dict | None:
        """The map and read-only tools, or None to fall through."""
        try:
            orientation = await ha_data.collect_orientation(question=None)
        except Exception as exc:  # noqa: BLE001 — a failed map is a
            # fallback, not an error.
            log.warning("onboarding: could not collect the map (%s)", exc)
            return None
        result = await _claude(
            engine.run_analyst,
            onboarding.build_orientation_prompt(memory, orientation),
            onboarding.RECOMMEND_SYSTEM, eff_model(),
            TIMEOUT_S, ANALYST_MAX_TURNS, "card", job="onboarding",
            priority=run_queue.PRESS)
        return result

    async def snapshot() -> dict:
        """The whole slimmed home in one tool-free turn: what shipped."""
        # Any category works as a bundle shape here — we want the home, not
        # a topic — so borrow the broadest one available.
        shape = {"id": "onboarding", "title": "Home overview",
                 "focus": "A broad survey of this home."}
        try:
            bundle = await ha_data.collect_bundle(shape, eff_history_days())
        except Exception as exc:  # noqa: BLE001 — report, don't 500
            # `exc` is whatever the bundle collector hit, so its text is not
            # ours and is not written for anyone to read. The log gets it;
            # the response gets the one sentence that tells the user what to
            # do.
            log.warning("onboarding bundle failed: %s", exc, exc_info=True)
            raise web.HTTPBadGateway(text="could not read Home Assistant")
        return await _claude(
            engine.run_claude, onboarding.build_prompt(memory, bundle),
            onboarding.RECOMMEND_SYSTEM, eff_model(), TIMEOUT_S, 8, "card",
            job="onboarding", priority=run_queue.PRESS)

    def read(result: dict | None) -> dict | None:
        """The reply as recommendations, or None for "that did not work"."""
        if not result:
            return None
        # Claimed as a card run: it proposes the card set, and "everything
        # brAIn sent to Claude about the house" should include it.
        _record_usage(result, "onboarding")
        if not result.get("ok"):
            return None
        try:
            return onboarding.parse_recommendations(result.get("text") or "")
        except ValueError as exc:
            log.info("onboarding: the recommendations did not parse (%s)", exc)
            return None

    result = await searching()
    parsed = read(result)
    if parsed is None:
        log.warning("onboarding: the searching pass produced nothing (%s) — "
                    "posting the whole home instead",
                    (result or {}).get("error") or "unreadable reply")
        fallback = await snapshot()
        parsed = read(fallback)
        if parsed is None:
            raise web.HTTPBadGateway(
                text=(fallback.get("error") if fallback else "")
                or "recommendation failed")
    return web.json_response(await asyncio.to_thread(
        onboarding.save_recommendations, parsed))


async def h_onboarding_accept(request: web.Request) -> web.Response:
    body = await request.json()
    picked = body.get("accept")
    if not isinstance(picked, list):
        raise web.HTTPBadRequest(text="accept must be a list of indexes")
    # The shipped half. Two lists because there are two kinds of card and
    # only one of them is created — the other already exists in the code
    # and is admitted to this home's set.
    shipped = body.get("shipped")
    if shipped is not None and not isinstance(shipped, list):
        raise web.HTTPBadRequest(text="shipped must be a list of category ids")
    created = await asyncio.to_thread(onboarding.accept, picked, shipped)
    # The one automation the recommend pass offered to try, when it was
    # ticked: into the ask bar's own drop, so it is drafted, refused or
    # simulated over this house's history and graded against what the
    # household did, exactly as a typed sentence is — and its week starts
    # when it lands. Nothing is written to the house by this press.
    tried = ""
    if body.get("try_rule"):
        rule = (await asyncio.to_thread(onboarding.stored_recommendations)
                ).get("try_rule")
        sentence = card_runs_area._opportunity_sentence((rule or {}).get("sentence") or "")
        if sentence:
            tried = await asyncio.to_thread(
                intents.request, sentence, "onboarding", None, trial=True)
            if tried:
                await asyncio.to_thread(onboarding.mark_tried, tried)
    return web.json_response({"created": created, "onboarded": True,
                              "tried": tried,
                              "shipped": prompt_store.load_overrides()["accepted"]})


async def h_onboarding_skip(request: web.Request) -> web.Response:
    await asyncio.to_thread(onboarding.skip)
    return web.json_response({"onboarded": True})


async def h_onboarding_reset(request: web.Request) -> web.Response:
    await asyncio.to_thread(onboarding.reset)
    return web.json_response({"onboarded": False})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/onboarding", h_onboarding)
    app.router.add_get("/api/notify/setup", h_notify_setup)
    app.router.add_post("/api/notify/setup", h_notify_setup_save)
    app.router.add_get("/api/onboarding/notify", h_onboarding_notify)
    app.router.add_post("/api/onboarding/notify", h_onboarding_notify_save)
    app.router.add_post("/api/onboarding/learn", h_onboarding_learn)
    app.router.add_post("/api/onboarding/recommend", h_onboarding_recommend)
    app.router.add_post("/api/onboarding/accept", h_onboarding_accept)
    app.router.add_post("/api/onboarding/skip", h_onboarding_skip)
    app.router.add_post("/api/onboarding/reset", h_onboarding_reset)
