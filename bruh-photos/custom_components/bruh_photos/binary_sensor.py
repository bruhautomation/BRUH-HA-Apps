"""On while an album cannot be synced, with the reason."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import PhotosEntity, track_albums


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    track_albums(coordinator, async_add_entities,
                 lambda album_id: (SyncProblem(coordinator, album_id, "problem"),))


class SyncProblem(PhotosEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return bool(self.album.get("problem"))

    @property
    def extra_state_attributes(self) -> dict:
        since = self.album.get("problem_since")
        return {
            "reason": self.album.get("problem") or None,
            "since": datetime.fromtimestamp(since, tz=timezone.utc).isoformat(timespec="seconds") if since else None,
        }
