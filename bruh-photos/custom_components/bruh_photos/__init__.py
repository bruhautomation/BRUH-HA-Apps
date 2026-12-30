"""BRUH Photos: shared albums, kept in Home Assistant's media folder.

The BRUH Photos add-on reads the albums and saves the photos. This
integration is the other half: for each album a photo count, the last sync,
a problem sensor and a Sync now button, polled from the add-on, and actions
that do what the page does (services.py). It never
reaches Google or Apple itself and is never told an album's link.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.loader import async_get_integration

from .api import PhotosAddonClient
from .const import CONF_HOST, CONF_PORT, DEFAULT_PORT, DOMAIN, TOKEN_PATH
from .coordinator import PhotosCoordinator
from .fingerprint import record_loaded
from .services import register

# What this Home Assistant loaded (fingerprint.py), written at setup. The
# add-on's run.sh reads it to say whether an update needs a restart.
LOADED_FILE = ".bruh_photos/integration.json"

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    version = str((await async_get_integration(hass, DOMAIN)).version)
    await hass.async_add_executor_job(record_loaded, hass.config.path(LOADED_FILE), version)
    register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = PhotosAddonClient(
        async_get_clientsession(hass),
        entry.data.get(CONF_HOST, "local-bruh-photos"),
        int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        Path(hass.config.path(TOKEN_PATH)),
    )
    coordinator = PhotosCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()
    hass.data[DOMAIN][entry.entry_id] = coordinator

    @callback
    def drop_removed() -> None:
        """An album removed in the panel takes its device along. Left behind,
        it holds its entity names, and the same album added again gets `_2`."""
        if coordinator.away or not coordinator.last_update_success or "albums" not in (coordinator.data or {}):
            return
        registry = dr.async_get(hass)
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            if not any(coordinator.album(ident) for domain, ident in device.identifiers if domain == DOMAIN):
                registry.async_remove_device(device.id)

    # Before the platforms listen, so the names are free when they add.
    drop_removed()
    entry.async_on_unload(coordinator.async_add_listener(drop_removed))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: DeviceEntry
) -> bool:
    """An album removed in the panel can be deleted here; others would come back."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
    return coordinator is not None and not any(coordinator.album(album_id) for album_id in ids)
