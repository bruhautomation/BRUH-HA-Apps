"""Taking over from the `gardenrx` integration, this one's name before 0.4.0.

Home Assistant knows an integration by its domain, so the renamed one is new
to it. On its first setup this moves the old entry's device and sensors here,
with their areas, names and voice exposure, and renames `sensor.gardenrx_*`
to `sensor.bruh_garden_*`, which carries the history and statistics along.
Then the old entry and the files it left in /config go. A sensor somebody
gave an id of their own keeps it.
"""

from __future__ import annotations

import logging
import os
import shutil

import aiohttp

from homeassistant.config_entries import ConfigEntry, OperationNotAllowed
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

OLD_DOMAIN = "gardenrx"
OLD_PATHS = ("custom_components/gardenrx", ".gardenrx")


async def async_take_over(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Move everything the old integration had to ``entry``. Safe to repeat."""
    paths = [hass.config.path(p) for p in OLD_PATHS]
    old_entries = hass.config_entries.async_entries(OLD_DOMAIN)
    if not old_entries and not await hass.async_add_executor_job(
        lambda: any(os.path.isdir(p) for p in paths)
    ):
        return
    for old in old_entries:
        try:
            unloaded = await hass.config_entries.async_unload(old.entry_id)
        except OperationNotAllowed as err:
            raise ConfigEntryNotReady("The earlier integration is still starting") from err
        if not unloaded:
            raise ConfigEntryNotReady("The earlier integration did not stop")
        _move_registries(hass, old, entry)
        await hass.config_entries.async_remove(old.entry_id)
        _LOGGER.info("Took over the sensors of the earlier %s integration", OLD_DOMAIN)

    cards = hass.data.get(OLD_DOMAIN, {}).get("cards_registered")
    if isinstance(cards, str):
        from homeassistant.components.frontend import remove_extra_js_url

        remove_extra_js_url(hass, cards)
    await _forget_discovery(hass)
    for path in paths:
        await hass.async_add_executor_job(shutil.rmtree, path, True)


def _move_registries(hass: HomeAssistant, old: ConfigEntry, entry: ConfigEntry) -> None:
    devices, entities = dr.async_get(hass), er.async_get(hass)
    moved = dr.async_entries_for_config_entry(devices, old.entry_id)
    for device in moved:
        # The sensors go between the two: a device that loses an entry takes
        # that entry's entities with it.
        devices.async_update_device(device.id, add_config_entry_id=entry.entry_id)
    for ent in er.async_entries_for_config_entry(entities, old.entry_id):
        # Unloading leaves an "unavailable" state, and only an entity with
        # none may change its integration.
        hass.states.async_remove(ent.entity_id)
        entities.async_update_entity_platform(
            ent.entity_id,
            DOMAIN,
            new_config_entry_id=entry.entry_id,
            new_unique_id=ent.unique_id.replace(OLD_DOMAIN, DOMAIN, 1),
            new_device_id=ent.device_id,
        )
        new_id = ent.entity_id.replace(OLD_DOMAIN, DOMAIN)
        if new_id != ent.entity_id and not entities.async_get(new_id) and not hass.states.get(new_id):
            entities.async_update_entity(ent.entity_id, new_entity_id=new_id)
    for device in moved:
        devices.async_update_device(
            device.id,
            new_identifiers={(DOMAIN, entry.entry_id)},
            remove_config_entry_id=old.entry_id,
        )


async def _forget_discovery(hass: HomeAssistant) -> None:
    """Drop the app's old announcement, which the Supervisor repeats at every
    start of Home Assistant and which nothing answers any more."""
    host, token = os.environ.get("SUPERVISOR"), os.environ.get("SUPERVISOR_TOKEN")
    if not host or not token:
        return
    session = async_get_clientsession(hass)
    kwargs = {
        "headers": {"Authorization": f"Bearer {token}"},
        "timeout": aiohttp.ClientTimeout(total=10),
    }
    try:
        async with session.get(f"http://{host}/discovery", **kwargs) as resp:
            found = ((await resp.json()).get("data") or {}).get("discovery") or []
        for row in found:
            if row.get("service") == OLD_DOMAIN:
                async with session.delete(f"http://{host}/discovery/{row['uuid']}", **kwargs):
                    pass
    except (aiohttp.ClientError, TimeoutError, ValueError, AttributeError, KeyError) as err:
        _LOGGER.debug("Could not drop the old announcement: %s", err)
