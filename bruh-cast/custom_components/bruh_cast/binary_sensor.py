"""Whether each screen is showing a page right now, and which."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import CastEntity, track_new_screens


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    track_new_screens(coordinator, async_add_entities, lambda sid: [CastConnected(coordinator, sid)])


class CastConnected(CastEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, screen_id: str) -> None:
        super().__init__(coordinator, screen_id, "connected")

    @property
    def is_on(self) -> bool:
        return bool(self.screen.get("connected"))

    @property
    def extra_state_attributes(self) -> dict:
        return {"showing": self.screen.get("showing_title") or None, "path": self.screen.get("showing") or None}
