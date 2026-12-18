"""The machine's CPU and memory, and the app using the most CPU.

The numeric sensors go unavailable when the add-on has stopped measuring —
a CPU figure from an hour ago is not a CPU figure — and say why in the
coordinator's data, which the binary sensor (which never goes unavailable)
carries as its `reason`.

Each sensor shows the reading it last chose to write, and a new reading is
written only when it moved enough (publish.Throttle): a figure that changes
by a tenth of a point every 15 seconds is history nobody reads. The busiest
app is held steady by the add-on (its busiest.py), and its top-ten list is
kept out of the recorder.
"""
from __future__ import annotations

import time

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TaskManagerEntity
from .publish import Throttle

QUIET = "Nothing notably busy"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    add_entities([
        MachineCpuSensor(coordinator, entry, "cpu"),
        MachineMemorySensor(coordinator, entry, "memory"),
        BusiestAppSensor(coordinator, entry, "busiest_app"),
        BusiestAppCpuSensor(coordinator, entry, "busiest_app_cpu"),
    ])


class _Measured(TaskManagerEntity, SensorEntity):
    def __init__(self, coordinator, entry, key: str) -> None:
        super().__init__(coordinator, entry, key)
        self._throttle = Throttle()
        self._shown: dict = {}
        self._was_available: bool | None = None
        self._consider()

    @property
    def available(self) -> bool:
        return super().available and bool(self.data.get("available"))

    @property
    def shown(self) -> dict:
        """The coordinator's data as of the last reading written."""
        return self._shown

    def _reading(self, data: dict):
        """(number, key) the throttle judges; a change of key always writes."""
        raise NotImplementedError

    def _consider(self) -> bool:
        available = self.available
        changed = available != self._was_available
        self._was_available = available
        if available:
            value, key = self._reading(self.data)
            if self._throttle.offer(value, time.monotonic(), key) or changed:
                self._shown = self.data
                return True
        return changed

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._consider():
            self.async_write_ha_state()


class MachineCpuSensor(_Measured):
    _attr_name = "CPU"
    _attr_icon = "mdi:cpu-64-bit"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return (self.shown.get("machine") or {}).get("cpu")

    def _reading(self, data: dict):
        return (data.get("machine") or {}).get("cpu"), None

    @property
    def extra_state_attributes(self) -> dict:
        m = self.shown.get("machine") or {}
        return {"cpus": m.get("cpus"), "load": m.get("load")}


class MachineMemorySensor(_Measured):
    _attr_name = "Memory used"
    _attr_icon = "mdi:memory"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return (self.shown.get("machine") or {}).get("mem_percent")

    def _reading(self, data: dict):
        return (data.get("machine") or {}).get("mem_percent"), None

    @property
    def extra_state_attributes(self) -> dict:
        m = self.shown.get("machine") or {}
        return {"used_bytes": m.get("mem_used"), "total_bytes": m.get("mem_total")}


def _busiest(data: dict) -> dict:
    return data.get("busiest") or {}


def _busiest_cpu(data: dict):
    """The named app's CPU; while nothing is notably busy, the highest."""
    if data.get("busiest"):
        return data["busiest"].get("cpu")
    top = data.get("top") or []
    return top[0].get("cpu") if top else None


class BusiestAppSensor(_Measured):
    _attr_name = "Busiest app"
    _attr_icon = "mdi:speedometer"
    # Ten apps' figures change every reading; history keeps the name.
    _unrecorded_attributes = frozenset({"top"})

    @property
    def native_value(self):
        if self.shown.get("busiest"):
            return _busiest(self.shown).get("name")
        return QUIET if self.shown.get("top") else None

    def _reading(self, data: dict):
        return _busiest(data).get("cpu"), _busiest(data).get("key")

    @property
    def extra_state_attributes(self) -> dict:
        busiest = _busiest(self.shown)
        return {
            "slug": busiest.get("slug"),
            "cpu_percent": busiest.get("cpu"),
            "memory_mb": busiest.get("memory_mb"),
            "floor_percent": self.shown.get("busiest_floor"),
            "top": self.shown.get("top") or [],
            "level": self.shown.get("level"),
        }


class BusiestAppCpuSensor(_Measured):
    _attr_name = "Busiest app CPU"
    _attr_icon = "mdi:chart-line"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return _busiest_cpu(self.shown)

    def _reading(self, data: dict):
        return _busiest_cpu(data), None
