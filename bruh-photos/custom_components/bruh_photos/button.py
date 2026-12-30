"""Sync an album now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import PhotosAddonError
from .const import DOMAIN
from .entity import PhotosEntity, track_albums


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    track_albums(coordinator, async_add_entities,
                 lambda album_id: (SyncNow(coordinator, album_id, "sync_now"),))


class SyncNow(PhotosEntity, ButtonEntity):
    async def async_press(self) -> None:
        try:
            await self.coordinator.client.sync(self._album_id)
        except PhotosAddonError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
