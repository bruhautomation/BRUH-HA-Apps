"""One poll of the add-on, shared by every BRUH Photos entity."""

from __future__ import annotations

from datetime import timedelta
import logging
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PhotosAddonAway, PhotosAddonClient, PhotosAddonError
from .const import AWAY_S, DOMAIN, SCAN_INTERVAL_S

_LOGGER = logging.getLogger(__name__)


class PhotosCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, client: PhotosAddonClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_S),
        )
        self.client = client
        self.away = ""                   # why the add-on did not answer the last poll
        self._answered = 0.0

    async def _async_update_data(self) -> dict:
        try:
            data = await self.client.summary()
        except PhotosAddonAway as err:
            self.away = str(err)
            # Home Assistant logs a failed update as an error, and an add-on
            # that is restarting is none. What it said last is kept, and
            # PhotosEntity says that nobody can vouch for it. After a refusal
            # there is nothing to keep: returning it would read as recovered.
            if self.data is None or not self.last_update_success or time.monotonic() - self._answered > AWAY_S:
                raise UpdateFailed(self.away) from err
            return self.data
        except PhotosAddonError as err:
            self.away = ""
            raise UpdateFailed(str(err)) from err
        self.away, self._answered = "", time.monotonic()
        return data

    def album(self, album_id: str) -> dict | None:
        for album in (self.data or {}).get("albums", []):
            if album.get("id") == album_id:
                return album
        return None
