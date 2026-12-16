"""Sensors for Breville+ appliances."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import BrevilleConfigEntry
from .appliance import ERROR_OPTIONS, MODEL_BOV950, REPORTED_MODE_OPTIONS, CookState
from .coordinator import (
    CONNECTION_STATES,
    Appliance,
    BrevilleCoordinator,
    account_identifier,
    house_time,
)
from .entity import BrevilleEntity, async_add_appliance_entities

PARALLEL_UPDATES = 0

@dataclass(frozen=True, kw_only=True)
class BrevilleSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Appliance], StateType | datetime]
    models: frozenset[str] | None = None
    always_available: bool = False
    # A reading kept while the appliance is out of contact: the last value it
    # reported, marked as old (stale, as_of), rather than unavailable. A reading
    # that exists only during a cook (preheat, time remaining) has no value to
    # keep, so it reads unknown, marked the same way: the appliance is out of
    # contact, which the status sensor says, and the entity is not broken.
    last_known_fn: Callable[[Appliance], StateType | datetime] | None = None


def _finish_last_seen(appliance: Appliance) -> datetime | None:
    """When the cook open as contact went was due to finish, as last seen."""
    cook = appliance.last_cook
    if not cook or cook.get("ended_at") or not cook.get("finish_at"):
        return None
    return dt_util.parse_datetime(cook["finish_at"])


SENSORS: tuple[BrevilleSensorDescription, ...] = (
    BrevilleSensorDescription(
        key="status",
        device_class=SensorDeviceClass.ENUM,
        options=[state.value for state in CookState],
        value_fn=lambda a: a.status.state.value,
        always_available=True,
    ),
    BrevilleSensorDescription(
        key="current_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda a: a.status.current_temp_c,
        last_known_fn=lambda a: a.last_temp_c,
    ),
    BrevilleSensorDescription(
        key="preheat",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda a: a.status.preheat_pct,
        last_known_fn=lambda a: None,
    ),
    BrevilleSensorDescription(
        key="time_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda a: a.status.time_remaining_s,
        last_known_fn=lambda a: None,
    ),
    BrevilleSensorDescription(
        key="cook_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda a: a.status.ends_at,
        last_known_fn=_finish_last_seen,
    ),
    BrevilleSensorDescription(
        key="active_mode",
        device_class=SensorDeviceClass.ENUM,
        options=REPORTED_MODE_OPTIONS,
        models=frozenset({MODEL_BOV950}),
        value_fn=lambda a: a.status.mode if a.status.active else None,
        last_known_fn=lambda a: None,
    ),
    BrevilleSensorDescription(
        key="error",
        device_class=SensorDeviceClass.ENUM,
        options=ERROR_OPTIONS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda a: a.status.error,
        # The last error the appliance reported in contact ("none" with none),
        # as the Problem sensor keeps it, and unknown when it has never been
        # heard from. Being offline is not a device error: the Status sensor
        # says it, with the reason.
        last_known_fn=lambda a: a.last_error,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrevilleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([BrevilleAccountSensor(entry.runtime_data)])
    async_add_appliance_entities(
        entry,
        async_add_entities,
        lambda coordinator, appliance: (
            BrevilleSensor(coordinator, appliance, description)
            for description in SENSORS
            if description.models is None or appliance.model in description.models
        ),
    )


class BrevilleAccountSensor(CoordinatorEntity[BrevilleCoordinator], SensorEntity):
    """How the Breville account stands: the connection, as the state; the appliances
    found, the last good poll, and any appliance on the account that is not driven
    (with the reason), as attributes. Never the email or a token."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "account"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = CONNECTION_STATES

    def __init__(self, coordinator: BrevilleCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        brand = coordinator.brand
        self._attr_unique_id = f"account_{entry.entry_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={account_identifier(entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
            manufacturer=brand,
            name=f"{brand} account",
        )

    @property
    def available(self) -> bool:
        # It says how the connection stands, including when it is down.
        return True

    @property
    def native_value(self) -> str:
        return self.coordinator.connection

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self.coordinator.account_summary()
        summary.pop("connection")
        return summary


class BrevilleSensor(BrevilleEntity, SensorEntity, RestoreEntity):
    entity_description: BrevilleSensorDescription

    def __init__(self, coordinator, appliance, description: BrevilleSensorDescription) -> None:
        super().__init__(coordinator, appliance, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # What the integration's own record lacks (an appliance already offline
        # when it began to be kept, or a record lost with its config entry) is
        # taken from this entity's last state, which Home Assistant keeps
        # across restarts, before the first state is written.
        key = self.entity_description.key
        if key not in ("status", "error"):
            return
        if (last := await self.async_get_last_state()) is None:
            return
        if key == "status":
            self.coordinator.adopt_last_state(self.appliance, last.attributes)
        elif last.state in ERROR_OPTIONS:
            self.coordinator.adopt_last_error(self.appliance, last.state, last.attributes)
        else:
            return
        # The appliance's other entities were written before this one.
        self.coordinator.async_update_listeners()

    @property
    def available(self) -> bool:
        if self.entity_description.key == "status":
            # Offline is what this sensor says, with the reason as attributes.
            return self.appliance.on_account
        if self.entity_description.last_known_fn is not None:
            # Out of contact it keeps the last value, marked as old.
            return self.appliance.on_account
        if self.entity_description.always_available:
            return self.cloud_available
        return super().available

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        key = self.entity_description.key
        if key != "status":
            if self.entity_description.last_known_fn is None or self.coordinator.in_contact(
                self.appliance
            ):
                return None
            return self.coordinator.last_known(self.appliance)
        appliance = self.appliance
        attrs = {
            "last_contact": house_time(appliance.last_contact),
            "last_cook": self.coordinator.cook_summary(appliance),
        }
        if (note := self.coordinator.cook_note(appliance)) is not None:
            attrs["last_cook_note"] = note
        attrs.update(self.coordinator.offline_attributes(appliance))
        # The controls that are unavailable, and that they come back online:
        # an unavailable entity carries no attributes of its own.
        attrs.update(self.coordinator.controls_report(appliance))
        return attrs

    @property
    def native_value(self) -> StateType | datetime:
        if self.entity_description.key == "status" and not self.cloud_available:
            return CookState.OFFLINE.value
        last_known = self.entity_description.last_known_fn
        if last_known is not None and not self.coordinator.in_contact(self.appliance):
            return last_known(self.appliance)
        return self.entity_description.value_fn(self.appliance)
