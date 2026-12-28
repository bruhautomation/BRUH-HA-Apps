"""Back to its own dashboard, and load the page again, for each screen."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import run_action
from .const import DOMAIN
from .entity import CastEntity, track_new_screens


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    track_new_screens(
        coordinator,
        async_add_entities,
        lambda sid: [CastButton(coordinator, sid, key) for key in ("go_home", "reload")],
    )


class CastButton(CastEntity, ButtonEntity):
    def __init__(self, coordinator, screen_id: str, key: str) -> None:
        super().__init__(coordinator, screen_id, key)
        self._action = key

    @property
    def available(self) -> bool:
        return super().available and bool(self.screen.get("connected"))

    async def async_press(self) -> None:
        await run_action(self.hass, self._action, {"screen": self._screen_id})
