"""BRUH Garden sensors.

Each sensor's state is the one number a person would put on a dashboard, and
its attributes carry what the BRUH Garden cards draw: the cards find a sensor by
its `bruh_garden` attribute rather than by entity id, so a renamed entity keeps
its card. The long lists are kept out of the recorder — a database row per
poll of every recent harvest would be history nobody asked for.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import ATTR_KIND, DOMAIN, VERSION
from .coordinator import GardenCoordinator


@dataclass(frozen=True, kw_only=True)
class GardenSensorDescription(SensorEntityDescription):
    kind: str
    value: Callable[[dict], Any]
    attrs: Callable[[dict], dict[str, Any]]


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _harvest_attrs(d: dict) -> dict[str, Any]:
    h = d.get("harvest") or {}
    return {
        "year": h.get("year"),
        "total_value": h.get("total_value"),
        "picks": h.get("picks"),
        # One row per crop picked this season: lb, value, picks, last pick and
        # the season's sprays on it, as the app summed them.
        "by_crop": h.get("by_crop", []),
        "recent": h.get("recent", []),
        "units": h.get("units", []),
        "crops": d.get("crops", []),
    }


def _spray_attrs(d: dict) -> dict[str, Any]:
    s = d.get("sprays") or {}
    last = s.get("last") or {}
    return {
        "days_ago": last.get("days_ago"),
        # Every spray on the latest date, in the sentence the app's Today shows.
        "summary": last.get("summary"),
        "count": last.get("count"),
        "products": last.get("products", []),
        "crops": last.get("crops", []),
        "this_year": s.get("this_year"),
        # "20 sprays this year", worded once in the app, as Today shows it.
        "this_year_text": last.get("thisYearText"),
        "recent": s.get("recent", []),
        "queued": s.get("queued", []),
        "phi": (d.get("phi") or {}).get("crops", []),
    }


SENSORS: tuple[GardenSensorDescription, ...] = (
    GardenSensorDescription(
        key="harvest_season",
        translation_key="harvest_season",
        kind="harvest",
        native_unit_of_measurement="lb",
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
        value=lambda d: (d.get("harvest") or {}).get("total_lb"),
        attrs=_harvest_attrs,
    ),
    GardenSensorDescription(
        key="harvest_value",
        translation_key="harvest_value",
        kind="harvest_value",
        native_unit_of_measurement="USD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value=lambda d: (d.get("harvest") or {}).get("total_value"),
        attrs=lambda d: {"year": (d.get("harvest") or {}).get("year")},
    ),
    GardenSensorDescription(
        key="last_spray",
        translation_key="last_spray",
        kind="sprays",
        device_class=SensorDeviceClass.DATE,
        value=lambda d: _date(((d.get("sprays") or {}).get("last") or {}).get("date")),
        attrs=_spray_attrs,
    ),
    GardenSensorDescription(
        key="queued_sprays",
        translation_key="queued_sprays",
        kind="queued",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: len((d.get("sprays") or {}).get("queued", [])),
        attrs=lambda d: {"queued": (d.get("sprays") or {}).get("queued", [])},
    ),
    GardenSensorDescription(
        key="pre_harvest_intervals",
        translation_key="pre_harvest_intervals",
        kind="phi",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: (d.get("phi") or {}).get("active_count"),
        attrs=lambda d: {"crops": (d.get("phi") or {}).get("crops", [])},
    ),
    GardenSensorDescription(
        key="low_stock",
        translation_key="low_stock",
        kind="inventory",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: (d.get("inventory") or {}).get("low_count"),
        attrs=lambda d: {
            "items": (d.get("inventory") or {}).get("items", []),
            "low_pct": (d.get("inventory") or {}).get("low_pct"),
            "unsure_count": (d.get("inventory") or {}).get("unsure_count"),
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GardenCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(GardenSensor(coordinator, entry, desc) for desc in SENSORS)


class GardenSensor(CoordinatorEntity[GardenCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset(
        {"by_crop", "recent", "crops", "units", "queued", "phi", "items", "products"}
    )
    entity_description: GardenSensorDescription

    def __init__(
        self, coordinator: GardenCoordinator, entry: ConfigEntry, desc: GardenSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = desc
        self._attr_unique_id = f"{DOMAIN}_{desc.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="BRUH Garden",
            manufacturer="BRUH Automation",
            model="BRUH Garden add-on",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator.data or {})

    @property
    def last_reset(self) -> datetime | None:
        """A season's totals start again on 1 January."""
        if self.entity_description.state_class != SensorStateClass.TOTAL:
            return None
        year = ((self.coordinator.data or {}).get("harvest") or {}).get("year")
        # Not before 2027: statistics take the first last_reset they see for a
        # new season, and would count the one already under way twice.
        if not isinstance(year, int) or year < 2027:
            return None
        return dt_util.start_of_local_day(date(year, 1, 1))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        return {ATTR_KIND: self.entity_description.kind, **self.entity_description.attrs(data)}
