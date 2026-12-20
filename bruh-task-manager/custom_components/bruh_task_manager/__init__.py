"""BRUH Task Manager integration: sensors over the add-on's state mirror.

There are no services. What to do about a runaway app is an automation's
decision, and Home Assistant already has the action for it
(`hassio.addon_restart`); a second way to restart an app would be a second
thing to keep in step with the Supervisor.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, ENTITY_IDS, is_generic_entity_id
from .coordinator import TaskManagerCoordinator
from .fingerprint import record_loaded

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # What this Home Assistant loaded (fingerprint.py, taken at import), for the
    # add-on's run.sh: it says a restart is needed only when the code it deploys
    # differs from this.
    await hass.async_add_executor_job(record_loaded, hass.config.path(".bruh_task_manager/integration.json"))
    migrate_entity_ids(hass, entry)
    coordinator = TaskManagerCoordinator(hass)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def migrate_entity_ids(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Give an entity registered under Home Assistant's nameless fallback id
    (``sensor.sensor_<n>``) the id its siblings follow. An id of any other
    shape was chosen by somebody, so it is left alone, as is one whose
    target is already taken."""
    registry = er.async_get(hass)
    for key, wanted in ENTITY_IDS.items():
        domain = wanted.partition(".")[0]
        current = registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
        if (current is None or current == wanted or not is_generic_entity_id(current)
                or registry.async_get(wanted) is not None
                or hass.states.get(wanted) is not None):
            continue
        registry.async_update_entity(current, new_entity_id=wanted)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded
