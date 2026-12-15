"""Binary sensors for Breville+ appliances."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BrevilleConfigEntry
from .appliance import MODEL_BOV950
from .coordinator import Appliance
from .entity import BrevilleEntity, async_add_appliance_entities

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class BrevilleBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[Appliance], bool | None]
    models: frozenset[str] | None = None


BINARY_SENSORS: tuple[BrevilleBinarySensorDescription, ...] = (
    BrevilleBinarySensorDescription(
        key="cooking",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=lambda a: a.status.active,
    ),
    BrevilleBinarySensorDescription(
        key="door",
        device_class=BinarySensorDeviceClass.DOOR,
        models=frozenset({MODEL_BOV950}),
        value_fn=lambda a: a.status.door_open,
    ),
    BrevilleBinarySensorDescription(
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda a: a.status.error != "none",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrevilleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_appliance_entities(
        entry,
        async_add_entities,
        lambda coordinator, appliance: (
            BrevilleBinarySensor(coordinator, appliance, description)
            for description in BINARY_SENSORS
            if description.models is None or appliance.model in description.models
        ),
    )


class BrevilleBinarySensor(BrevilleEntity, BinarySensorEntity):
    entity_description: BrevilleBinarySensorDescription

    def __init__(self, coordinator, appliance, description: BrevilleBinarySensorDescription) -> None:
        super().__init__(coordinator, appliance, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        # The problem and cooking sensors read on or off while the appliance is
        # offline: the last error seen stands, and cooking keeps what it was
        # when contact went.
        if self.entity_description.key in ("problem", "cooking"):
            return self.appliance.on_account
        return super().available

    def _has_error(self) -> bool:
        return self.coordinator.error(self.appliance) not in ("none", None)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        key = self.entity_description.key
        if key == "cooking" and not self.coordinator.in_contact(self.appliance):
            return self.coordinator.last_known(self.appliance)
        if key == "problem" and not self._has_error():
            # Out of contact with no error behind it: why, since when and what
            # to try, on this entity, so a read of it alone says the appliance
            # cannot be heard (cause: offline). It turns on for that only when
            # it is a fault (offline_problem: a cook open as contact went, the
            # cloud or the sign-in) past OFFLINE_PROBLEM_AFTER; an appliance
            # only unplugged between cooks, or a shorter drop, is off.
            if offline := self.coordinator.offline_attributes(self.appliance):
                return {"cause": "offline", **offline}
        return None

    @property
    def is_on(self) -> bool | None:
        appliance = self.appliance
        if self.entity_description.key == "cooking" and not self.coordinator.in_contact(appliance):
            # The last known value, marked as old: on when a cook was open as
            # contact went (the status sensor's offline_reason says it may have
            # ended since), otherwise off; unknown when it has never been heard
            # from and no cook is kept.
            if self.coordinator.nothing_known(appliance):
                return None
            return self.coordinator.cook_open(appliance)
        if self.entity_description.key == "problem":
            # The error last reported (kept while it is offline, and across a
            # restart), or out of contact in a way that is a fault past
            # OFFLINE_PROBLEM_AFTER (offline_problem). Its offline_since,
            # offline_reason and offline_to_try say since when, why and what to try.
            return self._has_error() or self.coordinator.offline_problem(appliance)
        return self.entity_description.value_fn(appliance)
