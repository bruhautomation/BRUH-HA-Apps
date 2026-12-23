"""Base entity shared by sensors, binary_sensors, and buttons."""
from __future__ import annotations

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import BruhMinecraftCoordinator

# Where Home Assistant shows an app's page; the old address is gone from 2026.5.
APP_PAGES = "config/app" if (MAJOR_VERSION, MINOR_VERSION) >= (2026, 2) else "hassio/addon"


class BruhMinecraftEntity(CoordinatorEntity[BruhMinecraftCoordinator]):
    """Base class providing device_info + stable unique_id prefix."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BruhMinecraftCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{key}"
        version = (coordinator.data or {}).get("stats", {}).get("version")
        slug = self.state_info.get("slug")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "server")},
            name=MODEL,
            manufacturer=MANUFACTURER,
            model=MODEL,
            sw_version=version or "unknown",
            configuration_url=f"homeassistant://{APP_PAGES}/{slug}/info" if slug else None,
        )

    @property
    def stats(self) -> dict:
        return (self.coordinator.data or {}).get("stats", {})

    @property
    def state_info(self) -> dict:
        return (self.coordinator.data or {}).get("state", {})
