"""The device each screen is, shared by its entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CastCoordinator


class CastEntity(CoordinatorEntity[CastCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CastCoordinator, screen_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._screen_id = screen_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{screen_id}_{key}"
        screen = coordinator.screen(screen_id) or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, screen_id)},
            name=f"{screen.get('name') or 'Screen'} screen",
            manufacturer="BRUH Automation",
            model="TECHO5 device" if screen.get("kind") == "device" else "Browser",
            suggested_area=screen.get("area") or None,
        )

    @property
    def screen(self) -> dict:
        return self.coordinator.screen(self._screen_id) or {}

    @property
    def available(self) -> bool:
        return super().available and not self.coordinator.away and bool(self.screen)


def track_new_screens(coordinator: CastCoordinator, add_entities, make) -> None:
    """Entities for every screen now, and for any let in later, without a reload."""
    known: set[str] = set()

    def check() -> None:
        now = {s["id"] for s in (coordinator.data or {}).get("screens", []) if s.get("id")}
        known.intersection_update(now)      # one removed and added again is new again
        new = sorted(now - known)
        if new:
            known.update(new)
            add_entities([entity for screen_id in new for entity in make(screen_id)])

    check()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(check))
