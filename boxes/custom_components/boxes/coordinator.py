"""One poll of the app, shared by every Boxes entity, and the events it gives."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BoxesClient, BoxesError
from .const import DOMAIN, EVENT_ADDED, EVENT_FINISHED, SCAN_INTERVAL_S

_LOGGER = logging.getLogger(__name__)
EVENTS = {"add": EVENT_ADDED, "complete": EVENT_FINISHED}


class BoxesCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, client: BoxesClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_S),
        )
        self.client = client
        self._last_event: int | None = None

    async def _async_update_data(self) -> dict:
        try:
            data = await self.client.summary()
        except BoxesError as err:
            raise UpdateFailed(str(err)) from err
        self._fire(data)
        return data

    def _fire(self, data: dict) -> None:
        """An event for each box added or finished since the last poll. The
        first poll only takes its place: what happened while Home Assistant
        was off is not news now."""
        seen, last = self._last_event, int(data.get("last_event") or 0)
        self._last_event = last
        if seen is None:
            return
        for event in reversed(data.get("events") or []):
            if event["id"] > seen and event.get("box") and event["kind"] in EVENTS:
                self.hass.bus.async_fire(EVENTS[event["kind"]], {**event["box"], "by": event["who"]})

    async def act(self, action: str, data: dict, who: str = "Home Assistant") -> dict:
        """One change, and every entity up to date when it returns. The app's
        own sentence is the error, so it reaches the automation's trace."""
        try:
            result = await self.client.action(action, data, who)
        except BoxesError as err:
            raise HomeAssistantError(str(err)) from err
        if action != "get":
            await self.async_refresh()
        return result
