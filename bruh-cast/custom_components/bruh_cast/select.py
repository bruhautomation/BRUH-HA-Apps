"""Which dashboard each screen shows when nothing else was put on it."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    track_new_screens(coordinator, async_add_entities, lambda sid: [CastDashboard(coordinator, sid)])


class CastDashboard(CastEntity, SelectEntity):
    def __init__(self, coordinator, screen_id: str) -> None:
        super().__init__(coordinator, screen_id, "dashboard")

    @property
    def options(self) -> list[str]:
        names = list(self.coordinator.choices())
        current = self.current_option
        return names if current is None or current in names else [current, *names]

    @property
    def current_option(self) -> str | None:
        home = self.screen.get("home")
        for name, target in self.coordinator.choices().items():
            if target == home:
                return name
        return self.screen.get("home_title") or None

    async def async_select_option(self, option: str) -> None:
        target = self.coordinator.choices().get(option, option)
        await run_action(self.hass, "set", {"screen": self._screen_id, "changes": {"home": target}})
