"""The machine's CPU, memory and swap, the app using the most CPU, and the app
using the most memory.

The numeric sensors go unavailable when the add-on has stopped measuring —
a CPU figure from an hour ago is not a CPU figure — and say why in the
coordinator's data, which the binary sensor (which never goes unavailable)
carries as its `reason`.

Each sensor shows the reading it last chose to write, and a new reading is
written only when it moved enough (publish.Throttle): a figure that changes
by a tenth of a point every 15 seconds is history nobody reads. The app
sensors and Machine swap used are also rewritten every few minutes
(`REFRESH_S`), so their lists, words and figures never lag the add-on by more
than that. Busiest app and Busiest app CPU share one chosen reading (`_Shown`),
so the name and the figure are always from the same one. The busiest app
is chosen by the add-on from each app's CPU averaged over a few minutes
(its busiest.py), and every CPU figure here about apps is that average; the
top-ten lists are kept out of the recorder.

A ranking is published only when every running app was measured. With one
missing (the Supervisor's stats call failed, or an app has just started and
its CPU needs a second reading) the app sensors read unknown with a
`reason`: a figure for "the busiest" that left an app out may be the wrong
app, and a small number with no app beside it reads as a quiet house.
"""
from __future__ import annotations

import time

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TaskManagerEntity, when
from .publish import Throttle

# How often a sensor with lists and figures in its attributes is rewritten
# when its own number has not moved by a point (publish.Throttle's refresh).
REFRESH_S = 300.0

QUIET = "Nothing notably busy"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    busiest = _Shown(_busiest_reading, REFRESH_S)
    add_entities([
        MachineCpuSensor(coordinator, entry, "cpu"),
        MachineMemorySensor(coordinator, entry, "memory"),
        MachineSwapSensor(coordinator, entry, "swap"),
        BusiestAppSensor(coordinator, entry, "busiest_app", busiest),
        BusiestAppCpuSensor(coordinator, entry, "busiest_app_cpu", busiest),
        MostMemorySensor(coordinator, entry, "most_memory"),
    ])


class _Shown:
    """The reading last chosen to be written. Entities that must agree are
    given the same one: each asks about every update, and the first to ask
    decides for all of them."""

    def __init__(self, reading, refresh: float | None = None) -> None:
        self._reading = reading  # data -> (number, key), what the throttle judges
        self._throttle = Throttle(refresh=refresh)
        self.data: dict = {}
        self._asked: tuple | None = None
        self._write = False

    def consider(self, data: dict, available: bool) -> bool:
        """Whether this update is written: a reading worth it, or a change of
        availability. A new key (the app named) counts as a reading worth it."""
        before = self._asked
        if before is not None and before[0] is data and before[1] == available:
            return self._write
        self._asked = (data, available)
        self._write = before is None or before[1] != available
        if available:
            value, key = self._reading(data)
            if self._throttle.offer(value, time.monotonic(), key) or self._write:
                self.data, self._write = data, True
        return self._write


class _Measured(TaskManagerEntity, SensorEntity):
    _refresh: float | None = None

    def __init__(self, coordinator, entry, key: str, shown: _Shown | None = None) -> None:
        super().__init__(coordinator, entry, key)
        self._shown = shown or _Shown(self._reading, self._refresh)
        self._consider()

    @property
    def available(self) -> bool:
        return super().available and bool(self.data.get("available"))

    @property
    def shown(self) -> dict:
        """The coordinator's data as of the last reading written."""
        return self._shown.data

    def _reading(self, data: dict):
        """(number, key) the throttle judges; a change of key always writes."""
        raise NotImplementedError

    def _consider(self) -> bool:
        return self._shown.consider(self.data, self.available)

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._consider():
            self.async_write_ha_state()


class MachineCpuSensor(_Measured):
    # Named for the whole machine: under the "BRUH Task Manager" device a bare
    # "CPU" read as the add-on's own usage. The entity id is const.ENTITY_IDS'
    # and does not follow the name, so this rename moves no automation.
    _attr_name = "Machine CPU"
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
    _attr_name = "Machine memory used"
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


class MachineSwapSensor(_Measured):
    """0% with a total of 0 on a machine that has no swap; unknown while the
    add-on is one that did not mirror it yet. Full swap is not a problem on
    its own, so `swap_state` and `swap_says` say whether anything needs doing
    (the add-on's machine.py judges it) and `held_by` which apps hold it."""

    _attr_name = "Machine swap used"
    _attr_icon = "mdi:swap-horizontal"
    _refresh = REFRESH_S
    # The figures in the words move all day; history keeps whether it
    # needed attention.
    _unrecorded_attributes = frozenset({"swap_says", "verdict", "held_by", "apps",
                                        "read_back_bytes_per_second",
                                        "put_aside_bytes_per_second"})
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return (self.shown.get("machine") or {}).get("swap_percent")

    def _reading(self, data: dict):
        m = data.get("machine") or {}
        return m.get("swap_percent"), m.get("swap_state")

    @staticmethod
    def _short(m: dict) -> bool | None:
        state = m.get("swap_state")
        return None if state in (None, "unknown") else state == "short"

    @property
    def extra_state_attributes(self) -> dict:
        m = self.shown.get("machine") or {}
        return {
            "used_bytes": m.get("swap_used"),
            "total_bytes": m.get("swap_total"),
            "needs_attention": self._short(m),
            # The names and words brAIn's task_manager_status and the page have.
            "swap_state": m.get("swap_state"),
            "swap_says": m.get("swap_says"),
            "verdict": m.get("swap_says"),  # its name in 0.2.9
            "held_by": m.get("swap_held_by"),
            "apps": m.get("swap_apps") or [],
            "read_back_bytes_per_second": m.get("swap_in_rate"),
            "put_aside_bytes_per_second": m.get("swap_out_rate"),
        }


def _names(names: list) -> str:
    shown = ", ".join(str(n) for n in names[:3])
    return shown + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def _gap(data: dict, field: str, what: str) -> str | None:
    """Why the apps cannot be ranked by ``field`` ("cpu" or "memory") on this
    reading, or None when every running app was measured."""
    if data.get("apps_error"):
        return f"The apps could not be measured, so {what} is not known. " \
               f"{data['apps_error']}"
    missing = data.get(f"unmeasured_{field}") or []
    if missing:
        return f"Not every running app could be measured ({_names(missing)}), " \
               f"so {what} is not known."
    return None


def _cpu_gap(data: dict) -> str | None:
    return _gap(data, "cpu", "the busiest app")


def _busiest(data: dict) -> dict:
    return data.get("busiest") or {}


def _busiest_cpu_row(data: dict) -> dict:
    """The app whose CPU is published: the one named, or while nothing is
    notably busy, the highest. Empty when the apps could not all be read."""
    if _cpu_gap(data):
        return {}
    if data.get("busiest"):
        return data["busiest"]
    top = data.get("top") or []
    return top[0] if top else {}


def _busiest_reading(data: dict):
    """What decides a write of Busiest app and Busiest app CPU: the figure
    shown, and the app named (or that nothing is, or that it is not known)."""
    if _cpu_gap(data):
        return None, "unmeasured"
    return _busiest_cpu_row(data).get("cpu"), _busiest(data).get("key")


def _held_note(data: dict) -> str | None:
    """Says so when the app named is not the highest in `top` right now."""
    busiest, top = _busiest(data), data.get("top") or []
    if not busiest or not top or top[0].get("key") == busiest.get("key"):
        return None
    margin = data.get("busiest_margin")
    hold = data.get("busiest_hold_s")
    rule = (f" Another app takes its place after leading it by {margin:g} points "
            f"for {hold / 60:g} minutes in a row, so the name does not flip "
            "between apps that are close."
            if isinstance(margin, (int, float)) and isinstance(hold, (int, float))
            else "")
    return (f"{top[0].get('name')} is higher right now ({top[0].get('cpu')}%); "
            f"{busiest.get('name')} is still named.{rule}")


class BusiestAppSensor(_Measured):
    _attr_name = "Busiest app"
    _attr_icon = "mdi:speedometer"
    # Ten apps' figures change every reading; history keeps the name.
    _unrecorded_attributes = frozenset({"top", "checked_at"})

    @property
    def native_value(self):
        if _cpu_gap(self.shown):
            return None
        if self.shown.get("busiest"):
            return _busiest(self.shown).get("name")
        return QUIET if self.shown.get("top") else None

    @property
    def extra_state_attributes(self) -> dict:
        reason = _cpu_gap(self.shown)
        busiest = {} if reason else _busiest(self.shown)
        return {
            "slug": busiest.get("slug"),
            "cpu_percent": busiest.get("cpu"),
            "memory_mb": busiest.get("memory_mb"),
            "floor_percent": self.shown.get("busiest_floor"),
            "averaged_over_minutes": self.shown["busiest_window_s"] / 60
            if isinstance(self.shown.get("busiest_window_s"), (int, float)) else None,
            "top": [] if reason else self.shown.get("top") or [],
            "note": None if reason else _held_note(self.shown),
            "reason": reason,
            "level": self.shown.get("level"),
            "checked_at": when(self.shown.get("generated_at")),
        }


class BusiestAppCpuSensor(_Measured):
    _attr_name = "Busiest app CPU"
    _attr_icon = "mdi:chart-line"
    _unrecorded_attributes = frozenset({"checked_at"})
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return _busiest_cpu_row(self.shown).get("cpu")

    @property
    def extra_state_attributes(self) -> dict:
        row = _busiest_cpu_row(self.shown)
        return {"app": row.get("name"), "slug": row.get("slug"),
                "reason": _cpu_gap(self.shown),
                "checked_at": when(self.shown.get("generated_at"))}


def _memory_gap(data: dict) -> str | None:
    return _gap(data, "memory", "the app using the most memory")


def _most_memory(data: dict) -> dict:
    if _memory_gap(data):
        return {}
    top = data.get("top_memory") or []
    return top[0] if top else {}


class MostMemorySensor(_Measured):
    """The app using the most memory, with its size; Machine memory used says how
    full the machine is, this says who is filling it."""

    _attr_name = "Most memory"
    _attr_icon = "mdi:memory-arrow-down"
    _refresh = REFRESH_S
    _unrecorded_attributes = frozenset({"top"})

    @property
    def native_value(self):
        return _most_memory(self.shown).get("name")

    def _reading(self, data: dict):
        row = _most_memory(data)
        total = (data.get("machine") or {}).get("mem_total")
        share = row.get("memory_mb") * 1048576 / total * 100 \
            if row.get("memory_mb") is not None and total else None
        return share, row.get("key") or ("unmeasured" if _memory_gap(data) else None)

    @property
    def extra_state_attributes(self) -> dict:
        reason = _memory_gap(self.shown)
        row = _most_memory(self.shown)
        total = (self.shown.get("machine") or {}).get("mem_total")
        return {
            "slug": row.get("slug"),
            "memory_mb": row.get("memory_mb"),
            "percent_of_machine": round(row["memory_mb"] * 1048576 / total * 100, 1)
            if row.get("memory_mb") is not None and total else None,
            "top": [] if reason else self.shown.get("top_memory") or [],
            "reason": reason,
        }
