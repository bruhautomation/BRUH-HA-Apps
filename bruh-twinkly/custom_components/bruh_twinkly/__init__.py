"""BRUH Twinkly — calm looks for Twinkly lights, in Home Assistant.

The BRUH Twinkly add-on owns the lights: it renders looks, writes them into
the lights' own memory and keeps the list of lights and saved looks in its
/data. This integration is the other half: a light and a look picker for
each set of lights, polled from the add-on, and services that do what the
panel's buttons do. It never talks to the lights itself — every change goes
through the add-on, so only one thing ever holds a light's login token (a
Twinkly keeps one at a time, and two clients would log each other out).
"""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.loader import async_get_integration

from .api import TwinklyAddonClient, TwinklyAddonError
from .const import (
    ACTIONS,
    ARRANGEMENTS,
    MAX_LAYERS,
    PREVIEW_HOLD_MAX_S,
    CONF_HOST,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
    READ_ONLY,
    SERVICE_DELETE_LOOK,
    SERVICE_GET_STATUS,
    SERVICE_PLAY_LOOK,
    SERVICE_PREVIEW_LOOK,
    SERVICE_REFRESH,
    SERVICE_SAVE_LOOK,
    SERVICE_SET_BRIGHTNESS,
    SERVICE_STOP_PREVIEW,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STYLES,
    TOKEN_PATH,
)
from .coordinator import TwinklyCoordinator
from .fingerprint import record_loaded
from .names import remove as remove_names, track_names

_LOGGER = logging.getLogger(__name__)

# What this Home Assistant loaded (fingerprint.py), written at setup. The
# add-on's run.sh reads it to say whether an update needs a restart.
LOADED_FILE = ".bruh_twinkly/integration.json"

PLATFORMS = [Platform.LIGHT, Platform.SELECT]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Which lights, by name, id or IP address. Left out, the only one there is.
_TREE = vol.All(cv.string, vol.Length(min=1, max=80))
_LOOK = vol.All(cv.string, vol.Length(min=1, max=80))
_PERCENT = vol.All(vol.Coerce(int), vol.Range(min=0, max=100))
_COLOR = vol.Match(r"^#?[0-9A-Fa-f]{6}$")
# A described look's layers: the add-on checks every setting and answers
# with the field that is wrong, so here only the outline is checked.
_LAYERS = vol.All(cv.ensure_list, [dict], vol.Length(min=1, max=MAX_LAYERS))
_LOOP = vol.All(vol.Coerce(int), vol.Range(min=4, max=60))
# What a look draws, shared by save_look and preview_look.
_DRAWS = {
    vol.Optional("style"): vol.In(STYLES),
    vol.Optional("colors"): vol.All(cv.ensure_list, [_COLOR], vol.Length(min=1, max=8)),
    # A white by color temperature, instead of colors.
    vol.Optional("kelvin"): vol.All(vol.Coerce(int), vol.Range(min=1500, max=9000)),
    vol.Optional("arrange"): vol.In(ARRANGEMENTS),
    vol.Optional("speed"): vol.All(vol.Coerce(int), vol.Range(min=1, max=10)),
    vol.Optional("strength"): _PERCENT,
    vol.Optional("density"): _PERCENT,
    vol.Optional("accent"): vol.Any(None, _COLOR),
    vol.Optional("brightness"): vol.All(vol.Coerce(int), vol.Range(min=5, max=100)),
    vol.Optional("seed"): vol.All(vol.Coerce(int), vol.Range(min=0, max=999999)),
    vol.Optional("layers"): _LAYERS,
    vol.Optional("loop"): _LOOP,
}

SCHEMAS = {
    SERVICE_PLAY_LOOK: vol.Schema({vol.Required("look"): _LOOK, vol.Optional("tree"): _TREE}),
    SERVICE_TURN_ON: vol.Schema({vol.Optional("tree"): _TREE}),
    SERVICE_TURN_OFF: vol.Schema({vol.Optional("tree"): _TREE}),
    SERVICE_SET_BRIGHTNESS: vol.Schema(
        {vol.Required("brightness"): _PERCENT, vol.Optional("tree"): _TREE}
    ),
    SERVICE_SAVE_LOOK: vol.Schema(
        {
            vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=40)),
            # One of your own looks to change, by name or id. Left out, a new look.
            vol.Optional("look"): _LOOK,
            # A look to start from (built-in or your own); the fields below change it.
            vol.Optional("based_on"): _LOOK,
            **_DRAWS,
            vol.Optional("blurb"): vol.All(cv.string, vol.Length(max=140)),
            vol.Optional("play", default=False): cv.boolean,
            vol.Optional("tree"): _TREE,
        }
    ),
    # Shown on the lights at once, nothing stored: a saved look by name, or
    # one described whole (layers, or a style and its settings).
    SERVICE_PREVIEW_LOOK: vol.Schema(
        {
            vol.Optional("look"): _LOOK,
            vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=40)),
            **_DRAWS,
            vol.Optional("hold"): vol.All(vol.Coerce(int), vol.Range(min=10, max=PREVIEW_HOLD_MAX_S)),
            vol.Optional("tree"): _TREE,
        }
    ),
    SERVICE_STOP_PREVIEW: vol.Schema({vol.Optional("tree"): _TREE}),
    SERVICE_DELETE_LOOK: vol.Schema({vol.Required("look"): _LOOK}),
    SERVICE_GET_STATUS: vol.Schema({}),
}


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    version = str((await async_get_integration(hass, DOMAIN)).version)
    await hass.async_add_executor_job(record_loaded, hass.config.path(LOADED_FILE), version)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = TwinklyAddonClient(
        async_get_clientsession(hass),
        entry.data.get(CONF_HOST, "local-bruh-twinkly"),
        int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        Path(hass.config.path(TOKEN_PATH)),
    )
    coordinator = TwinklyCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    track_names(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not any(isinstance(v, TwinklyCoordinator) for v in hass.data[DOMAIN].values()):
            for service in (*ACTIONS, SERVICE_REFRESH):
                hass.services.async_remove(DOMAIN, service)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Removed: the panel goes back to the names it holds itself."""
    await hass.async_add_executor_job(remove_names, hass)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: DeviceEntry
) -> bool:
    """Lights removed in the panel can be deleted here; others would come back."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
    if coordinator is None or any(coordinator.tree(tree_id) for tree_id in ids):
        return False
    for known in coordinator.known:  # found again later, they are new again
        known.difference_update(ids)
    return True


def _coordinator(hass: HomeAssistant) -> TwinklyCoordinator:
    for value in hass.data.get(DOMAIN, {}).values():
        if isinstance(value, TwinklyCoordinator):
            return value
    raise HomeAssistantError("BRUH Twinkly is not set up. Add it under Settings > Devices & services.")


async def run_action(hass: HomeAssistant, action: str, data: dict) -> dict:
    """One add-on action; its refusal becomes a HomeAssistantError carrying
    the add-on's own sentence, so it reaches the automation trace (or brAIn)
    instead of a green tick."""
    coordinator = _coordinator(hass)
    try:
        result = await coordinator.client.action(action, data)
    except TwinklyAddonError as err:
        raise HomeAssistantError(str(err)) from err
    if action not in READ_ONLY:
        # At once, not debounced: a light switched off in the UI should read
        # off when the call returns, not ten seconds later.
        await coordinator.async_refresh()
    return result


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_REFRESH):
        return

    def make(service: str):
        async def handle(call: ServiceCall) -> ServiceResponse:
            return await run_action(hass, service, dict(call.data))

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

    async def refresh(call: ServiceCall) -> None:
        await _coordinator(hass).async_request_refresh()

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh)
