"""BRUH Cast: Home Assistant's dashboards on any screen in the house.

The BRUH Cast add-on runs the pages and sends their pictures to the screens.
This integration is the other half: it gives the add-on a sign-in of its own
(house.py), tells it which TECHO5 devices there are, and makes each screen a
device here, with services that put a page on one.
"""

from __future__ import annotations

import base64
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.loader import async_get_integration

from .api import CastAddonClient, CastAddonError
from .const import (
    ACTIONS,
    ADMIN_ACTIONS,
    CONF_HOST,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
    SERVICE_GET_STATUS,
    SERVICE_LOOK,
    SERVICE_REFRESH,
    TOKEN_PATH,
)
from .coordinator import CastCoordinator
from .door import ProgramView
from .fingerprint import record_loaded
from .house import remove_access

# What this Home Assistant loaded (fingerprint.py), written at setup. The
# add-on's run.sh reads it to say whether an update needs a restart.
LOADED_FILE = ".bruh_cast/integration.json"

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SELECT]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_NAME = vol.All(cv.string, vol.Length(min=1, max=80))
_SCREEN = {vol.Required("screen"): _NAME}

SCHEMAS = {
    "show": vol.Schema(
        {
            **_SCREEN,
            vol.Required("target"): vol.All(cv.string, vol.Length(min=1, max=200)),
            vol.Optional("seconds"): vol.All(vol.Coerce(int), vol.Range(min=0, max=86400)),
        }
    ),
    "go_home": vol.Schema(_SCREEN),
    "reload": vol.Schema(_SCREEN),
    "hide": vol.Schema(_SCREEN),
    "set_screen": vol.Schema(
        {
            **_SCREEN,
            vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=40)),
            vol.Optional("home"): vol.All(cv.string, vol.Length(min=1, max=200)),
            vol.Optional("kiosk"): cv.boolean,
            vol.Optional("zoom"): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=3)),
            vol.Optional("theme"): vol.In(["dark", "light"]),
            vol.Optional("return_minutes"): vol.All(vol.Coerce(int), vol.Range(min=0, max=1440)),
        }
    ),
    "remove_screen": vol.Schema(_SCREEN),
    "approve_screen": vol.Schema(
        {
            vol.Required("code"): vol.All(cv.string, vol.Length(min=6, max=9)),
            vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=40)),
            vol.Optional("target"): vol.All(cv.string, vol.Length(min=1, max=200)),
        }
    ),
    "connect_device": vol.Schema({vol.Required("device"): _NAME}),
    "set_page": vol.Schema(
        {
            vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=40)),
            vol.Required("url"): vol.All(cv.string, vol.Length(min=8, max=2000)),
            vol.Optional("refresh"): vol.All(vol.Coerce(int), vol.Range(min=0, max=86400)),
        }
    ),
    "remove_page": vol.Schema({vol.Required("name"): _NAME}),
    "room_layout": vol.Schema(
        {
            vol.Optional("room"): _NAME,
            vol.Optional("do", default="get"): vol.In(["get", "try", "save", "change", "undo", "standard"]),
            vol.Optional("text"): vol.All(cv.string, vol.Length(max=65536)),
            vol.Optional("old"): vol.All(cv.string, vol.Length(max=65536)),
            vol.Optional("new"): vol.All(cv.string, vol.Length(max=65536)),
            vol.Optional("page"): vol.All(vol.Coerce(int), vol.Range(min=1, max=6)),
            vol.Optional("look"): vol.In(["day", "evening", "night"]),
        }
    ),
}


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    hass.http.register_view(ProgramView())
    version = str((await async_get_integration(hass, DOMAIN)).version)
    await hass.async_add_executor_job(record_loaded, hass.config.path(LOADED_FILE), version)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = CastAddonClient(
        async_get_clientsession(hass),
        entry.data.get(CONF_HOST, "local-bruh-cast"),
        int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        Path(hass.config.path(TOKEN_PATH)),
    )
    coordinator = CastCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        for service in list(hass.services.async_services_for_domain(DOMAIN)):
            hass.services.async_remove(DOMAIN, service)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Removed: the user it made goes too, and the add-on is signed out."""
    await remove_access(hass, entry)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: DeviceEntry
) -> bool:
    """Screens removed in the panel can be deleted here; others would come back."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
    return coordinator is not None and not any(coordinator.screen(sid) for sid in ids)


def _coordinator(hass: HomeAssistant) -> CastCoordinator:
    for value in hass.data.get(DOMAIN, {}).values():
        if isinstance(value, CastCoordinator):
            return value
    raise HomeAssistantError("BRUH Cast is not set up. Add it under Settings > Devices & services.")


async def run_action(hass: HomeAssistant, action: str, data: dict) -> dict:
    """One add-on action; its refusal becomes a HomeAssistantError carrying
    the add-on's own sentence, so it reaches the automation trace (or brAIn)
    instead of a green tick."""
    coordinator = _coordinator(hass)
    try:
        result = await coordinator.client.action(action, data)
    except CastAddonError as err:
        raise HomeAssistantError(str(err)) from err
    await coordinator.async_refresh()
    return result


async def _only_admin(hass: HomeAssistant, call: ServiceCall) -> None:
    """A person who is not an administrator may put a page on a screen, and
    not decide which screens there are. An automation has no person."""
    if call.context.user_id:
        user = await hass.auth.async_get_user(call.context.user_id)
        if user is None or not user.is_admin:
            raise Unauthorized(context=call.context)


def _register_services(hass: HomeAssistant) -> None:
    def make(service: str, action: str, admin: bool):
        async def handle(call: ServiceCall) -> ServiceResponse:
            if admin:
                await _only_admin(hass, call)
            data = dict(call.data)
            if service == "set_screen":
                data = {"screen": data.pop("screen"), "changes": data}
            return await run_action(hass, action, data)

        return handle

    for service, action in {**ACTIONS, **ADMIN_ACTIONS}.items():
        hass.services.async_register(
            DOMAIN,
            service,
            make(service, action, service in ADMIN_ACTIONS),
            schema=SCHEMAS[service],
            supports_response=SupportsResponse.OPTIONAL,
        )

    async def get_status(call: ServiceCall) -> ServiceResponse:
        await _only_admin(hass, call)
        coordinator = _coordinator(hass)
        await coordinator.async_refresh()
        if coordinator.away or not coordinator.last_update_success:
            raise HomeAssistantError(
                coordinator.away or str(coordinator.last_exception or "BRUH Cast is not answering."))
        return dict(coordinator.data)

    async def look(call: ServiceCall) -> ServiceResponse:
        await _only_admin(hass, call)
        try:
            picture = await _coordinator(hass).client.look(call.data["screen"])
        except CastAddonError as err:
            raise HomeAssistantError(str(err)) from err
        return {"content_type": "image/jpeg", "data": base64.b64encode(picture).decode()}

    async def refresh(call: ServiceCall) -> None:
        await _coordinator(hass).async_request_refresh()

    hass.services.async_register(
        DOMAIN, SERVICE_GET_STATUS, get_status, schema=vol.Schema({}), supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_LOOK, look, schema=vol.Schema(_SCREEN), supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh, schema=vol.Schema({}))
