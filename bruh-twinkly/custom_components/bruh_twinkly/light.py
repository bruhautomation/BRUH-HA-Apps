"""A light for each set of Twinkly lights: on, off and brightness.

Turning it on plays what the lights were last playing; the look itself is
the look picker beside it.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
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
    track_new_trees(coordinator, async_add_entities, lambda tid: TwinklyLight(coordinator, tid))


class TwinklyLight(TwinklyEntity, LightEntity):
    _attr_name = None  # the device's own name
    _attr_translation_key = "lights"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coordinator, tree_id: str) -> None:
        super().__init__(coordinator, tree_id, "light")

    @property
    def is_on(self) -> bool | None:
        return bool(self.tree.get("on"))

    @property
    def brightness(self) -> int | None:
        value = self.tree.get("brightness")
        if value is None:
            return None
        return max(1, round(int(value) * 255 / 100))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tree = self.tree
        return {
            "look": tree.get("playing"),
            "bulbs": tree.get("leds"),
            "host": tree.get("host"),
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_BRIGHTNESS in kwargs:
            percent = max(1, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255))
            await run_action(self.hass, "set_brightness", {"tree": self._tree_id, "brightness": percent})
        # On from an earlier answer is not sure: the app asks the lights, and
        # says so when they do not answer.
        if not self.is_on or self.tree.get("missed"):
            await run_action(self.hass, "turn_on", {"tree": self._tree_id})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await run_action(self.hass, "turn_off", {"tree": self._tree_id})
