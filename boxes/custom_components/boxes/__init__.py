"""Boxes: the household's projects, in Home Assistant.

The Boxes app owns the boxes (a SQLite file in its own /data) and the page in
the sidebar. This integration is the other half: a to-do list, a calendar and
sensors polled from the app, services that do what the page does, two events,
and the cards. It never touches the database. Every change goes to the app,
the one writer, so a box finished by voice and one finished on the page are
the same change and Undo takes back either.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import timedelta
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BoxesClient
from .const import (
    ACTIONS,
    CARDS_FILE,
    CARDS_URL_BASE,
    CONF_HOST,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
    READ_ONLY,
    REPEAT_UNITS,
    SERVICE_ACTIVE,
    SERVICE_ADD,
    SERVICE_COMPLETE,
    SERVICE_DELETE,
    SERVICE_GET,
    SERVICE_PROGRESS,
    SERVICE_REFRESH,
    SERVICE_REOPEN,
    SERVICE_STEP,
    SERVICE_UNDO,
    SERVICE_UPDATE,
    STATUSES,
    TOKEN_PATH,
    VERSION,
)
from .coordinator import BoxesCoordinator
from .fingerprint import record_loaded
from .reminder import start as start_reminder

_LOGGER = logging.getLogger(__name__)

# What this Home Assistant loaded (fingerprint.py), written at setup. The
# app's run.sh reads it to say whether an update needs a restart.
LOADED_FILE = ".boxes/integration.json"

# The cards' URL carries a hash of the file and follows it: an update that
# changed only the cards owes no restart, so the URL has to move without one.
CARDS_FOLLOW_S = 60

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR, Platform.TODO]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_BOX = vol.All(cv.string, vol.Length(min=1, max=500))
_AMOUNT = vol.All(vol.Coerce(float), vol.Range(min=0))
# Who History names. A person's own name is used when one is calling.
_BY = {vol.Optional("by"): vol.All(cv.string, vol.Length(min=1, max=60))}

_FIELDS = {
    vol.Optional("notes"): vol.All(cv.string, vol.Length(max=10000)),
    vol.Optional("label"): vol.All(cv.string, vol.Length(max=40)),
    vol.Optional("area"): vol.All(cv.string, vol.Length(max=80)),
    vol.Optional("person"): vol.All(cv.string, vol.Length(max=60)),
    # An empty date takes the date off.
    vol.Optional("date"): vol.Any(cv.date, "", None),
    vol.Optional("hours"): _AMOUNT,
    vol.Optional("cost"): _AMOUNT,
    # Empty is "not said", which 0 is not.
    vol.Optional("hours_spent"): vol.Any(None, "", _AMOUNT),
    vol.Optional("cost_spent"): vol.Any(None, "", _AMOUNT),
    vol.Optional("progress"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional("active"): cv.boolean,
    vol.Optional("steps"): vol.All(cv.ensure_list, [cv.string], vol.Length(max=100)),
    vol.Optional("repeat_every"): vol.All(vol.Coerce(int), vol.Range(min=1, max=365)),
    vol.Optional("repeat_unit"): vol.In(REPEAT_UNITS),
    vol.Optional("repeat_from"): vol.In(["due", "done"]),
    **_BY,
}

SCHEMAS = {
    SERVICE_ADD: vol.Schema({vol.Required("text"): _BOX, **_FIELDS}),
    SERVICE_UPDATE: vol.Schema({vol.Required("box"): _BOX, vol.Optional("text"): _BOX, **_FIELDS}),
    SERVICE_COMPLETE: vol.Schema({vol.Required("box"): _BOX, **_BY}),
    SERVICE_REOPEN: vol.Schema({vol.Required("box"): _BOX, **_BY}),
    SERVICE_PROGRESS: vol.Schema(
        {
            vol.Required("box"): _BOX,
            vol.Required("progress"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
            **_BY,
        }
    ),
    SERVICE_STEP: vol.Schema(
        {
            vol.Required("box"): _BOX,
            vol.Required("step"): _BOX,
            vol.Optional("done", default=True): cv.boolean,
            **_BY,
        }
    ),
    SERVICE_ACTIVE: vol.Schema(
        {vol.Required("box"): _BOX, vol.Optional("active", default=True): cv.boolean, **_BY}
    ),
    SERVICE_DELETE: vol.Schema({vol.Required("box"): _BOX, **_BY}),
    SERVICE_UNDO: vol.Schema({**_BY}),
    SERVICE_GET: vol.Schema(
        {
            vol.Optional("status"): vol.In(STATUSES),
            vol.Optional("query"): cv.string,
            vol.Optional("label"): cv.string,
            vol.Optional("area"): cv.string,
            vol.Optional("person"): cv.string,
            vol.Optional("after"): cv.date,
            vol.Optional("before"): cv.date,
            vol.Optional("limit"): vol.All(vol.Coerce(int), vol.Range(min=1, max=500)),
        }
    ),
}


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    await hass.async_add_executor_job(record_loaded, hass.config.path(LOADED_FILE), VERSION)
    await _register_cards(hass)
    return True


def _cards_url(path: Path, url_dir: str) -> str | None:
    """The cards' URL with the file's own hash on the end. Reads the file, so
    call it in the executor."""
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None
    return f"{url_dir}/{CARDS_FILE}?v={digest}"


async def _register_cards(hass: HomeAssistant) -> None:
    """Serve the card file from this folder and load it on every page, so no
    dashboard resource has to be added by hand."""
    from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
    from homeassistant.components.http import StaticPathConfig
    from homeassistant.helpers.event import async_track_time_interval

    path = Path(__file__).parent / "frontend" / CARDS_FILE
    url_dir = f"{CARDS_URL_BASE}/{VERSION}"
    await hass.http.async_register_static_paths([StaticPathConfig(url_dir, str(path.parent), True)])
    served = await hass.async_add_executor_job(_cards_url, path, url_dir)
    if served:
        add_extra_js_url(hass, served)

    async def follow(_now) -> None:
        nonlocal served
        now = await hass.async_add_executor_job(_cards_url, path, url_dir)
        if now and now != served:
            if served:
                remove_extra_js_url(hass, served)
            add_extra_js_url(hass, now)
            served = now

    async_track_time_interval(hass, follow, timedelta(seconds=CARDS_FOLLOW_S), cancel_on_shutdown=True)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = BoxesClient(
        async_get_clientsession(hass),
        entry.data.get(CONF_HOST, "local-boxes"),
        int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        Path(hass.config.path(TOKEN_PATH)),
    )
    coordinator = BoxesCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    start_reminder(hass, entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_options_changed))
    return True


async def _options_changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        for service in (*ACTIONS, SERVICE_REFRESH):
            hass.services.async_remove(DOMAIN, service)
    return unloaded


def _coordinator(hass: HomeAssistant) -> BoxesCoordinator:
    for value in hass.data.get(DOMAIN, {}).values():
        if isinstance(value, BoxesCoordinator):
            return value
    raise HomeAssistantError("Boxes is not set up. Add it under Settings > Devices & services.")


async def _who(hass: HomeAssistant, call: ServiceCall) -> str:
    """The person calling, for History; an automation is Home Assistant."""
    if call.data.get("by"):
        return call.data["by"]
    user = await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
    return user.name if user and user.name and not user.system_generated else "Home Assistant"


def _for_app(data: dict) -> dict:
    """A service's fields as the app's action takes them."""
    out = {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in data.items()}
    out.pop("by", None)
    if "active" in out:
        out["pinned"] = out.pop("active")
    if "repeat_unit" in out:
        every, unit = out.pop("repeat_every", 1), out.pop("repeat_unit")
        came_from = out.pop("repeat_from", "due")
        out["repeat"] = None if unit == "never" else {"every": every, "unit": unit, "from": came_from}
    elif "repeat_every" in out or "repeat_from" in out:
        raise HomeAssistantError("repeat_every and repeat_from need repeat_unit with them.")
    return out


def _register_services(hass: HomeAssistant) -> None:
    def make(service: str):
        async def handle(call: ServiceCall) -> ServiceResponse:
            return await _coordinator(hass).act(
                ACTIONS[service], _for_app(dict(call.data)), await _who(hass, call)
            )

        return handle

    for service in ACTIONS:
        hass.services.async_register(
            DOMAIN,
            service,
            make(service),
            schema=SCHEMAS[service],
            supports_response=(
                SupportsResponse.ONLY if service in READ_ONLY else SupportsResponse.OPTIONAL
            ),
        )

    async def refresh(_call: ServiceCall) -> None:
        await _coordinator(hass).async_refresh()

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh)
