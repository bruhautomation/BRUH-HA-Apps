"""The device each album is, shared by its entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PhotosCoordinator


class PhotosEntity(CoordinatorEntity[PhotosCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PhotosCoordinator, album_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._album_id = album_id
        self._attr_unique_id = f"{album_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, album_id)},
            name=self.album.get("name") or "Album",
            manufacturer="BRUH Photos",
            model="Shared album",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def album(self) -> dict:
        return self.coordinator.album(self._album_id) or {}

    @property
    def available(self) -> bool:
        return super().available and not self.coordinator.away and bool(self.album)


def track_albums(coordinator: PhotosCoordinator, add_entities, make) -> None:
    """Entities for every album now, and for any added later in the panel,
    without a reload."""
    known: set[str] = set()

    def check() -> None:
        new = [a["id"] for a in (coordinator.data or {}).get("albums", []) if a.get("id") and a["id"] not in known]
        if new:
            known.update(new)
            add_entities([entity for album_id in new for entity in make(album_id)])

    check()
    coordinator.async_add_listener(check)
