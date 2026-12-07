"""A look picker for each set of Twinkly lights.

Its options are every look in BRUH Twinkly, built-in and saved; choosing one
plays it, writing it into the lights' memory first when it is not there yet.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import run_action
from .const import DOMAIN
from .entity import TwinklyEntity, track_new_trees


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    track_new_trees(coordinator, async_add_entities, lambda tid: TwinklyLook(coordinator, tid))


class TwinklyLook(TwinklyEntity, SelectEntity):
    _attr_translation_key = "look"

    def __init__(self, coordinator, tree_id: str) -> None:
        super().__init__(coordinator, tree_id, "look")

    @property
    def options(self) -> list[str]:
        return self.coordinator.look_names()

    @property
    def current_option(self) -> str | None:
        tree = self.tree
        names = {lk.get("id"): lk.get("name") for lk in (self.coordinator.data or {}).get("looks", [])}
        if tree.get("look") in names:
            return names[tree["look"]]
        playing = tree.get("playing")
        return playing if playing in self.options else None

    async def async_select_option(self, option: str) -> None:
        await run_action(self.hass, "play_look", {"tree": self._tree_id, "look": option})
