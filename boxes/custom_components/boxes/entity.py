"""The one device every Boxes entity belongs to."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BoxesCoordinator


class BoxesEntity(CoordinatorEntity[BoxesCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: BoxesCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)},
            name="Boxes",
            manufacturer="BRUH Automation",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def boxes(self) -> list[dict]:
        """The open boxes, soonest first, then those with no date."""
        return (self.coordinator.data or {}).get("open") or []

    @property
    def finished(self) -> list[dict]:
        """The 20 finished last."""
        return (self.coordinator.data or {}).get("done") or []
