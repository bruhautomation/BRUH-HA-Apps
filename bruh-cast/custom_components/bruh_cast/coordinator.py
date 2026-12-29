"""One poll of the add-on, shared by every BRUH Cast entity."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CastAddonAway, CastAddonClient, CastAddonError
from .const import AWAY_S, DOMAIN, SCAN_INTERVAL_S
from .house import make_access, screen_devices

_LOGGER = logging.getLogger(__name__)


class CastCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: CastAddonClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_S),
        )
        self.entry = entry
        self.client = client
        self._access = asyncio.Lock()
        self.away = ""                   # why the add-on did not answer the last poll
        self._answered = 0.0

    async def _async_update_data(self) -> dict:
        try:
            data = await self._ask()
        except CastAddonAway as err:
            self.away = str(err)
            # Home Assistant logs a failed update as an error, and an add-on
            # that is restarting is none. What it said last is kept, and
            # CastEntity says that nobody can vouch for it. After a refusal
            # there is nothing to keep: returning it would read as recovered.
            if self.data is None or not self.last_update_success or time.monotonic() - self._answered > AWAY_S:
                raise UpdateFailed(self.away) from err
            return self.data
        except CastAddonError as err:
            self.away = ""
            raise UpdateFailed(str(err)) from err
        self.away, self._answered = "", time.monotonic()
        return data

    async def _ask(self) -> dict:
        data = await self.client.summary(screen_devices(self.hass))
        if data.get("needs_access"):
            async with self._access:
                await self.client.give_access(await make_access(self.hass, self.entry))
                data = await self.client.summary(screen_devices(self.hass))
        return data

    def screen(self, screen_id: str) -> dict | None:
        for screen in (self.data or {}).get("screens", []):
            if screen.get("id") == screen_id:
                return screen
        return None

    def choices(self) -> dict[str, str]:
        """Everything a screen can show, by the name a person picks."""
        out: dict[str, str] = {}
        for board in (self.data or {}).get("dashboards", []):
            out.setdefault(board["title"], board["path"])
            for view in board.get("views", []):
                out.setdefault(f"{board['title']} / {view['title']}", view["path"])
        for page in (self.data or {}).get("pages", []):
            out.setdefault(page["name"], f"web:{page['name']}")
        return out
