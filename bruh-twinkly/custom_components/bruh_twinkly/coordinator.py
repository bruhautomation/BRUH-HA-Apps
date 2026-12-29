"""One poll of the add-on, shared by every BRUH Twinkly entity."""

from __future__ import annotations

from datetime import timedelta
import logging
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TwinklyAddonAway, TwinklyAddonClient, TwinklyAddonError
from .const import AWAY_S, DOMAIN, SCAN_INTERVAL_S

_LOGGER = logging.getLogger(__name__)


class TwinklyCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, client: TwinklyAddonClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_S),
        )
        self.client = client
        self.away = ""                   # why the add-on did not answer the last poll
        self._answered = 0.0
        # The sets of lights each platform has made entities for (entity.py).
        self.known: list[set[str]] = []

    async def _async_update_data(self) -> dict:
        try:
            data = await self.client.summary()
        except TwinklyAddonAway as err:
            self.away = str(err)
            # Home Assistant logs a failed update as an error, and an add-on
            # that is restarting is none. What it said last is kept, and
            # TwinklyEntity says that nobody can vouch for it. After a refusal
            # there is nothing to keep: returning it would read as recovered.
            if self.data is None or not self.last_update_success or time.monotonic() - self._answered > AWAY_S:
                raise UpdateFailed(self.away) from err
            return self.data
        except TwinklyAddonError as err:
            self.away = ""
            raise UpdateFailed(str(err)) from err
        self.away, self._answered = "", time.monotonic()
        return data

    def tree(self, tree_id: str) -> dict | None:
        for tree in (self.data or {}).get("trees", []):
            if tree.get("id") == tree_id:
                return tree
        return None

    def look_names(self) -> list[str]:
        return [lk["name"] for lk in (self.data or {}).get("looks", []) if lk.get("name")]
