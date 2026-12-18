"""The names a household gives its lights in Home Assistant, for the add-on.

A set of lights is named by the Twinkly app, and the add-on's panel showed
that name even after the household renamed the device or its light here.
The add-on has no way into Home Assistant's registries (no Home Assistant
API), so this integration writes the names it holds to the file both sides
already share, /config/.bruh_twinkly/names.json, and the panel reads it.
Nothing crosses a network.

A renamed light wins over a renamed device: the light is what the household
sees and says. A name nobody changed is left out, so the panel's own Rename
and the Twinkly app's name still apply.
"""

from __future__ import annotations

import asyncio
import json
import os

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, NAMES_PATH


def given_names(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str]:
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    out: dict[str, str] = {}
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        tree_id = next((ident for domain, ident in device.identifiers if domain == DOMAIN), None)
        if not tree_id:
            continue
        entity_id = entities.async_get_entity_id("light", DOMAIN, f"{tree_id}_light")
        light = entities.async_get(entity_id) if entity_id else None
        name = (light.name if light else None) or device.name_by_user
        if name and name.strip():
            out[tree_id] = name.strip()
    return out


def _write(path: str, names: dict[str, str]) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        scratch = f"{path}.tmp"
        with open(scratch, "w", encoding="utf-8") as fh:
            json.dump({"trees": names}, fh)
        os.replace(scratch, path)
    except OSError:
        pass  # a read-only /config: the panel keeps the Twinkly names


def remove(hass: HomeAssistant) -> None:
    try:
        os.remove(hass.config.path(NAMES_PATH))
    except OSError:
        pass


def track_names(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Write the names now and again whenever a device or entity is renamed
    (or a new set of lights is added), only when they changed."""
    path = hass.config.path(NAMES_PATH)
    last: list[dict[str, str] | None] = [None]
    # One write at a time, each of the latest names: two writes in the
    # executor at once share the scratch file and can land out of order.
    lock = asyncio.Lock()

    async def flush() -> None:
        async with lock:
            await hass.async_add_executor_job(_write, path, dict(last[0] or {}))

    @callback
    def update(_event: Event | None = None) -> None:
        names = given_names(hass, entry)
        if names == last[0]:
            return
        last[0] = names
        entry.async_create_background_task(hass, flush(), "bruh_twinkly names")

    update()
    entry.async_on_unload(hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, update))
    entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, update))
