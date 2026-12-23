"""brAIn's conditions for automations: `cooldown`, `chance`, `is_available`.

Plain code, no Claude run.

- `cooldown`: passes at most once per period. "Tell me the freezer door is
  open, but not more than once every ten minutes" without a helper and a
  timestamp template.
- `chance`: passes a given percentage of the time. Pick the lamp at random,
  vary the greeting, simulate somebody home.
- `is_available`: passes when the entities are reporting (any or all of
  them), so an automation can skip a device that has dropped off instead
  of failing on it.

New-style integration conditions (`async_get_conditions`). Home Assistant
imports this module only when an automation uses one of them.

Each class answers both generations of Home Assistant's API: `_async_check`
is what 2026.10 and later call, and abstract there, so a class without it
stops every automation in the house from loading; `async_get_checker` is
what older cores ask for and hands back the same method.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

import voluptuous as vol

from homeassistant.const import CONF_OPTIONS, CONF_TARGET, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.condition import Condition, ConditionChecker, ConditionConfig
from homeassistant.helpers.target import (
    TargetSelection,
    async_extract_referenced_entity_ids,
)
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

_COOLDOWN_SCHEMA = vol.Schema({
    vol.Required(CONF_OPTIONS): {
        vol.Required("period"): vol.All(
            cv.positive_time_period, vol.Range(min=timedelta(seconds=1))),
    },
})

_CHANCE_SCHEMA = vol.Schema({
    vol.Required(CONF_OPTIONS): {
        vol.Required("percentage"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
    },
})

_AVAILABLE_SCHEMA = vol.Schema({
    vol.Required(CONF_TARGET): cv.TARGET_FIELDS,
    vol.Optional(CONF_OPTIONS, default={}): {
        vol.Optional("behavior", default="all"): vol.In(["any", "all"]),
    },
})


class CooldownCondition(Condition):
    """Passes, then not again until `period` has gone by.

    The clock is this condition's own, in this automation: it starts when the
    condition passes, so a run that stopped at an earlier condition does not
    use up the window. A restart or a reload of the automation starts it
    afresh, which errs towards one more notification rather than one fewer.
    """

    @classmethod
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        return _COOLDOWN_SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: ConditionConfig) -> None:
        super().__init__(hass, config)
        self._period: timedelta = (config.options or {})["period"]
        self._last: datetime | None = None

    def _async_check(self, **kwargs) -> bool:
        now = dt_util.utcnow()
        if self._last is not None and now - self._last < self._period:
            return False
        self._last = now
        return True

    async def async_get_checker(self) -> ConditionChecker:
        return self._async_check


class ChanceCondition(Condition):
    """Passes `percentage` per cent of the time."""

    @classmethod
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        return _CHANCE_SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: ConditionConfig) -> None:
        super().__init__(hass, config)
        self._percentage: float = (config.options or {})["percentage"]

    def _async_check(self, **kwargs) -> bool:
        return random.random() * 100 < self._percentage  # noqa: S311 — not security

    async def async_get_checker(self) -> ConditionChecker:
        return self._async_check


class IsAvailableCondition(Condition):
    """Passes when the targeted entities are reporting."""

    @classmethod
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        return _AVAILABLE_SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: ConditionConfig) -> None:
        super().__init__(hass, config)
        self._selection = TargetSelection(config.target or {})
        self._behavior: str = (config.options or {}).get("behavior", "all")

    def _async_check(self, **kwargs) -> bool:
        hass = self._hass
        found = async_extract_referenced_entity_ids(hass, self._selection, expand_group=False)
        entities = set(found.referenced) | set(found.indirectly_referenced)
        if not entities:
            return False
        up = [
            (state := hass.states.get(e)) is not None
            and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            for e in entities
        ]
        return any(up) if self._behavior == "any" else all(up)

    async def async_get_checker(self) -> ConditionChecker:
        return self._async_check


CONDITIONS: dict[str, type[Condition]] = {
    "cooldown": CooldownCondition,
    "chance": ChanceCondition,
    "is_available": IsAvailableCondition,
}


async def async_get_conditions(hass: HomeAssistant) -> dict[str, type[Condition]]:
    """brAIn's conditions."""
    return CONDITIONS
