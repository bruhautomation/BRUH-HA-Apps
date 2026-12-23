"""One poll of the add-on, shared by every BRUH Twinkly entity."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TwinklyAddonClient, TwinklyAddonError
from .const import DOMAIN, SCAN_INTERVAL_S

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
        # The sets of lights each platform has made entities for (entity.py).
        self.known: list[set[str]] = []

    async def _async_update_data(self) -> dict:
        try:
            return await self.client.summary()
        except TwinklyAddonError as err:
            raise UpdateFailed(str(err)) from err

    def tree(self, tree_id: str) -> dict | None:
        for tree in (self.data or {}).get("trees", []):
            if tree.get("id") == tree_id:
                return tree
        return None

    def look_names(self) -> list[str]:
        return [lk["name"] for lk in (self.data or {}).get("looks", []) if lk.get("name")]
