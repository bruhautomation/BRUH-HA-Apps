"""How many photos an album's folder holds, and when it last synced."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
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
                 lambda album_id: (PhotoCount(coordinator, album_id, "photos"),
                                   LastSync(coordinator, album_id, "last_sync")))


class PhotoCount(PhotosEntity, SensorEntity):
    """The files in the folder, videos included. An automation on this going
    up is "new photos came in"."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        album = self.album
        return album["photo_count"] + album["video_count"] if album else None

    @property
    def extra_state_attributes(self) -> dict:
        album = self.album
        if not album:
            return {}
        last = album.get("last") or {}
        return {
            "videos": album["video_count"],
            "folder": f"/media/{album['folder']}",
            "media_content_id": f"media-source://media_source/local/{album['folder']}",
            "size_mb": round(album["bytes"] / 1024**2),
            "last_added": last.get("added"),
            "last_removed": last.get("removed"),
        }


class LastSync(PhotosEntity, SensorEntity):
    """The last sync that went through whole."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> datetime | None:
        synced = self.album.get("synced")
        return datetime.fromtimestamp(synced, tz=timezone.utc) if synced else None
