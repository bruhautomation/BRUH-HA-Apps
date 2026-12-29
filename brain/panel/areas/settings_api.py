"""Settings over HTTP."""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

import addon_options
import atomic_write
import chat_session
import engine
import instructions
import model_plan
import notify_kinds
import permission_mode
import resident
import settings_store
import timed_actions
import usage_store

import areas.deep_review as review_area
import areas.schedule as schedule_area
import areas.status as status_area
import areas.voice as voice_area
from areas.options import (
    YOLO_FILE, YOLO_FILE_WAS, _publish_minecraft_house,
    addon_defaults, eff_skip_permissions, effective_options, startup_options,
    yolo_mode,
)
from areas.common import _exc_text, _findings_notify_target, person_only
from areas.jobs import _look_charge, _resident_tier

log = logging.getLogger("brain")


def _publish_yolo() -> None:
    """Write or remove the flag file the MCP server and the hooks read.
    Skipped on a dev checkout with no /data, the mirrors' rule."""
    path = YOLO_FILE
    if not path.parent.is_dir():
        return
    try:
        YOLO_FILE_WAS.unlink(missing_ok=True)
        was, on = path.exists(), yolo_mode()
        if on:
            atomic_write.write_text(path, "on\n", mode=0o644)
        elif was or path.is_symlink():
            path.unlink()
        if on != was:
            voice_area._refresh_claude_md()  # it says which way the switch is
    except OSError as exc:
        log.warning("Could not publish YOLO mode to %s: %s", path, exc)


def _publish_permission_mode() -> None:
    """Write the switch where a terminal session reads it when it starts.

    Called at startup, after a ⚙ save and after each poll of the add-on's
    options, so a Configuration-tab edit reaches the next terminal session
    without a restart. `publish` skips the write when nothing moved.
    """
    _publish_yolo()
    permission_mode.publish(eff_skip_permissions())
    _publish_minecraft_house()


# -- runtime settings (⚙ dialog) --------------------------------------------

def _investigations_a_day(settings: dict) -> list[dict]:
    """How many things a day brAIn may look closely into on the chosen model
    and dial (`resident.investigations_a_day`), for the model picker."""
    thinking = str(settings.get("thinking") or model_plan.DEFAULT_THINKING)
    return resident.investigations_a_day(
        _resident_tier(resident.JOB_INVESTIGATE, thinking), thinking,
        looks_on=_look_charge(thinking)[1])


def _settings_payload(settings: dict) -> dict:
    """The ⚙ dialog's view: panel settings + the live effective options.

    ``model_label`` is here for the chat, not the dialog: ⚙ is reachable
    from the Terminal tab, and the model picker's Default row names the
    global model this saves. Without it that row kept whatever the stream's
    opening snapshot said — so the row that was highlighted as *current*
    named a model the server had already been told to stop using, which is
    indistinguishable from a setting that did not save.
    """
    options = effective_options()
    return {
        # The lowest severity that rings a phone, read-only here: the page
        # says it in words ("Right now: ...") and never writes it.
        "settings": {**settings, **options,
                     "notify_min_severity": _findings_notify_target()[1],
                     "notify_service": _findings_notify_target()[0]},
        "model_label": chat_session.pretty_model(options["model"]),
        "personality_summary": voice_area._personality_row(),
        "instructions_behind": instructions.behind_count(),
        "scheduled": timed_actions.waiting(),
        "cameras_on": review_area.cameras_on(settings),
        "usage": schedule_area._usage_for_panel(settings),
        "addon_defaults": addon_defaults(),
        "options_synced": addon_options.snapshot() is not None,
        "models": engine.MODEL_CHOICES,
        "investigations_a_day": _investigations_a_day(settings),
        # The terminal sessions still running, and how each began: a flip
        # of "act without asking" reaches a terminal session only when it
        # STARTS, so ⚙ says which open ones did not get it. None is "could
        # not look", never "none open".
        "permission_sessions": permission_mode.terminal_sessions(),
    }


async def h_settings_get(request: web.Request) -> web.Response:
    await addon_options.refresh()
    payload = _settings_payload(settings_store.load())
    payload["plans"] = [
        {"id": p, "label": usage_store.PLAN_LABELS[p],
         "session_tokens": usage_store.PLAN_SESSION_TOKENS[p]}
        for p in settings_store.PLANS
    ]
    return web.json_response(payload)


# The panel settings that are a person's to change, and which way: the ones
# that let brAIn do, spend, keep or say more on its own, and what it reports
# and to whom. Switched on, raised, or with an entry added; an entry taken
# away; a phone chosen; any change. The other way (off, lower, fewer, no
# phone) is anybody's.
_ON_IS_MORE = ("yolo_mode", "auto_enabled", "budget_no_limit", "speak_first",
               "capture", "upgrade_advice_auto", "morning_brief")
_HIGHER_IS_MORE = {"budget_percent": int, "plan": settings_store.PLANS.index,
                   "refresh_mode": ("never", "changed", "always").index}
_ADDED_IS_MORE = ("camera_confirm", "occasion_calendars")
_REMOVED_IS_MORE = ("honeytoken_entities",)
_CHOSEN_IS_MORE = ("findings_notify_service",)
_EITHER_WAY = ("muted_sources", "holds_lifted", "notify_quiet_start",
               "notify_quiet_end")


def _rings_for_more(then: str, now: str) -> bool:
    """Whether another notification level would ring a phone for more than it
    does now. "" leaves the level to the add-on's option."""
    rank = settings_store.NOTIFY_LEVELS.index
    return then != now and (
        not then or rank(then) > rank(_findings_notify_target()[1]))


def _needs_a_person(panel: dict, options: dict) -> bool:
    """Whether this save changes one of those, read off the settings as they
    would be. A ValueError is a value that is not valid anyway."""
    # Emptied is not off: it may leave the add-on's own option, which is on.
    if options.get(permission_mode.OPTION, False) is not False:
        return True
    now, then = settings_store.load(), settings_store.merged(panel)
    return (any(then[k] and not now[k] for k in _ON_IS_MORE)
            or any(rank(then[k]) > rank(now[k])
                   for k, rank in _HIGHER_IS_MORE.items())
            or any(set(then[k]) - set(now[k]) for k in _ADDED_IS_MORE)
            or any(set(now[k]) - set(then[k]) for k in _REMOVED_IS_MORE)
            or any(then[k] and then[k] != now[k] for k in _CHOSEN_IS_MORE)
            or _rings_for_more(then["notify_level"], now["notify_level"])
            or any(then[k] != now[k] for k in _EITHER_WAY))


async def h_settings_put(request: web.Request) -> web.Response:
    """Save panel settings and/or add-on options.

    Option fields are written to the add-on's own options through the
    Supervisor, so the Configuration tab shows the same value the panel
    does. Without a Supervisor (or if it refuses the write) they fall back
    to the local override store and the panel keeps working.
    """
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="settings must be an object")
    options = {k: v for k, v in body.items() if settings_store.is_option(k)}
    panel = {k: v for k, v in body.items() if k not in options}
    try:
        clean_options = {k: settings_store.clean_option(k, v)
                         for k, v in options.items()}
        if _needs_a_person(panel, clean_options):
            person_only(request)
        settings = settings_store.save(panel) if panel else settings_store.load()
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc))
    if notify_kinds.SETTING in panel:
        # The `brain.notify` action sends by the published copy.
        await asyncio.to_thread(status_area.publish_status)
    if "yolo_mode" in panel:
        # The hooks and the MCP server read the flag file, the terminal and
        # the chat read the switch and their prompt: all moved at once.
        _publish_permission_mode()
        await asyncio.to_thread(voice_area._write_terminal_prompt)
        log.warning("YOLO mode turned %s",
                    "ON: brAIn now has no restrictions" if yolo_mode()
                    else "off")

    if clean_options:
        wrote_addon = False
        if addon_options.available():
            # An option has no "unset" state on the Configuration tab, so an
            # emptied number field means "back to the value the add-on
            # started with" rather than leaving a null behind. An emptied
            # model is different: "" is its real value (= let the CLI pick).
            startup = startup_options()
            resolved = {}
            for key, value in clean_options.items():
                if key == "model":
                    resolved[key] = value or ""
                else:
                    resolved[key] = startup[key] if value is None else value
            try:
                await addon_options.write(resolved)
                wrote_addon = True
            except addon_options.OptionsError as exc:
                log.warning("could not write add-on options (%s) — "
                            "storing locally instead", exc)
        # "Act without asking" is the one option a failed write may not
        # turn on locally. The local copy would outrank nothing the
        # Supervisor says (`eff_skip_permissions`) and be promoted nowhere
        # (`_options_sync`), so saving it would be a toast saying "on"
        # over a switch that stays off — refused instead, in words.
        refused_switch = (not wrote_addon and addon_options.available()
                          and clean_options.get(permission_mode.OPTION) is True)
        if refused_switch:
            clean_options.pop(permission_mode.OPTION)
        try:
            # Local store: authoritative only without a Supervisor. After a
            # successful add-on write we clear these so one value can't be
            # shadowed by a stale override.
            settings = settings_store.save(
                dict.fromkeys(clean_options) if wrote_addon else clean_options)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=_exc_text(exc))
        if permission_mode.OPTION in clean_options:
            _publish_permission_mode()
        if refused_switch:
            raise web.HTTPConflict(
                text="brAIn could not save that to the add-on's options, so "
                     "it is still asking. Try again, or turn it on from the "
                     "add-on's Configuration tab.")
        if not wrote_addon and clean_options:
            payload = _settings_payload(settings)
            # Said, so a toast can say the Configuration tab did not move.
            payload["saved_locally"] = sorted(clean_options)
            return web.json_response(payload)
    return web.json_response(_settings_payload(settings))


def routes(app: web.Application) -> None:
    app.router.add_get("/api/settings", h_settings_get)
    app.router.add_put("/api/settings", h_settings_put)
