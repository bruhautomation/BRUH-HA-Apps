"""Five sensors per printer, read from the add-on's state mirror.

`status` is the printer's own word for what it is doing (idle, prepare,
running, pause, finish, failed — lower-cased, never translated, so a word
added by a firmware update still reads as itself) with everything else as
attributes. Progress, time left and the two temperatures are their own
sensors because that is what a gauge, a history graph and a
numeric-state trigger ("tell me when it is under 10 minutes") want.

Printers added on the panel later get their sensors on the next refresh;
nobody has to reload the integration.
"""
from __future__ import annotations

import time

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import BruhBambuCoordinator

# Everything a card needs is on the status sensor, so a card names one
# entity per printer and reads one state rather than five.
ATTRS = ("file", "stage", "progress", "remaining_min", "layer", "total_layers", "speed",
         "chamber_light", "ams", "ams_units", "active_tray", "external_spool",
         "error_code", "hms_count", "hms", "hms_notes", "fans", "nozzle_c",
         "nozzle_target_c", "bed_c", "bed_target_c", "chamber_c", "nozzle_diameter",
         "connection_error", "host", "serial", "model", "printing", "ended_at", "waiting_print")
# What moves all through a print. A changed attribute is a new row in Home
# Assistant's database even when the state is the same, so a change to these
# alone is spread out (StatusSensor._due); any other change is written at the
# next poll. None of them is kept in the history: progress, time left, stage
# and the two temperatures have sensors of their own for that.
FAST = frozenset({"progress", "remaining_min", "layer", "stage", "active_tray", "ams_units",
                  "fans", "nozzle_c", "nozzle_target_c", "bed_c", "bed_target_c", "chamber_c"})
# One write of a fast change is earned every EARN_S, and up to SAVED of them
# are kept to be used LIVE_S apart: a print that starts is followed closely,
# and one that runs all day is still about 1,200 rows.
EARN_S, SAVED, LIVE_S = 75, 20, 15
# The nozzle and bed sensors: whole degrees, no closer together than this.
TEMPERATURE_S = 10


def _moved(old, new) -> bool:
    """Whether a value changed. A measurement (a float) that moved by less
    than one has not: a heater never holds still."""
    if isinstance(old, float) and isinstance(new, float):
        return abs(new - old) >= 1
    if isinstance(old, dict) and isinstance(new, dict):
        return any(_moved(old.get(k), new.get(k)) for k in old.keys() | new.keys())
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return any(map(_moved, old, new))
    return old != new


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            add_entities: AddEntitiesCallback) -> None:
    coordinator: BruhBambuCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = []
        coordinator.forget_deleted(known)
        for printer in (coordinator.data or {}).get("printers") or []:
            pid = printer.get("id")
            if not pid or pid in known:
                continue
            known.add(pid)
            new.extend(cls(coordinator, entry, printer) for cls in SENSORS)
        if new:
            add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class _PrinterSensor(CoordinatorEntity[BruhBambuCoordinator], SensorEntity):
    _attr_has_entity_name = True
    key = ""
    field = ""

    def __init__(self, coordinator, entry: ConfigEntry, printer: dict) -> None:
        super().__init__(coordinator)
        self._pid = printer["id"]
        self._attr_unique_id = f"{entry.entry_id}_{self._pid}_{self.key}"
        self._attr_translation_key = self.key
        self._attr_device_info = {
            "identifiers": {(DOMAIN, self._pid)},
            "name": printer.get("name") or "Bambu printer",
            "manufacturer": "Bambu Lab",
            "model": printer.get("model") or None,
            "serial_number": printer.get("serial"),
        }

    def _printer(self) -> dict | None:
        data = self.coordinator.data or {}
        if not data.get("available"):
            return None
        for printer in data.get("printers") or []:
            if printer.get("id") == self._pid:
                return printer
        return None

    @property
    def available(self) -> bool:
        printer = self._printer()
        return bool(printer and printer.get("online"))

    @property
    def native_value(self):
        printer = self._printer() or {}
        return printer.get(self.field)


class StatusSensor(_PrinterSensor):
    key, field = "status", "state"
    _unrecorded_attributes = FAST | {"ams", "external_spool", "hms_notes"}

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._written: dict = {}
        self._written_at = self._earned_at = time.monotonic()
        self._saved = float(SAVED)

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._due({"state": self.native_value, **self.extra_state_attributes}):
            super()._handle_coordinator_update()

    def _due(self, reading: dict) -> bool:
        now = time.monotonic()
        self._saved = min(SAVED, self._saved + (now - self._earned_at) / EARN_S)
        self._earned_at = now
        old = self._written
        changed = {k for k in old.keys() | reading.keys() if _moved(old.get(k), reading.get(k))}
        if not changed:
            return False
        # The stage of a printer that is not running is why it stopped.
        spread = changed <= FAST and ("stage" not in changed or reading["state"] == "running")
        if spread and (self._saved < 1 or now - self._written_at < LIVE_S):
            return False
        self._saved = max(0.0, self._saved - 1)
        self._written, self._written_at = reading, now
        return True

    @property
    def available(self) -> bool:
        # Never unavailable: an unavailable entity hides its attributes, and
        # the reason it is not reporting is one of them.
        return True

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        if not data.get("available"):
            return "unknown"
        printer = self._printer()
        if printer is None:
            return "removed"
        if not printer.get("online"):
            return "offline"
        return printer.get("state") or "unknown"

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data or {}
        printer = self._printer() or {}
        attrs = {k: printer.get(k) for k in ATTRS if printer.get(k) is not None}
        # The id the services take, and the mark the cards find printers by.
        attrs["bruh_bambu_printer"] = self._pid
        attrs["printer_name"] = printer.get("name") or self._pid
        # Said here because the camera is unavailable then, and hides its own.
        camera = printer.get("camera") or {}
        if printer.get("online") and camera.get("no_picture"):
            attrs["camera_problem"] = (
                f"The camera is not sending pictures{_since(camera)}. {camera.get('advice') or ''}").strip()
            # The same in parts: the card says the time the way the person
            # looking has set in Home Assistant, which is not known here.
            attrs["camera_advice"] = camera.get("advice") or ""
            if _out_at(camera):
                attrs["camera_problem_since"] = dt_util.utc_from_timestamp(int(_out_at(camera))).isoformat()
        if not data.get("available"):
            attrs["reason"] = data.get("reason")
        return attrs


def _out_at(camera: dict) -> float | None:
    """When the last picture before the outage came, as the panel's own box
    says it: one that came back for a moment since does not move it."""
    return camera.get("no_picture_since") or camera.get("last_picture_at")


def _since(camera: dict) -> str:
    """Since when, with the day once it is not today's."""
    at = _out_at(camera)
    if not at:
        return ""
    when = dt_util.as_local(dt_util.utc_from_timestamp(at))
    day = "" if when.date() == dt_util.now().date() else f"{when.day} {when:%b} "
    return f" since {day}{when:%H:%M}"


class ProgressSensor(_PrinterSensor):
    key, field = "progress", "progress"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT


class RemainingSensor(_PrinterSensor):
    key, field = "remaining", "remaining_min"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES


class _TemperatureSensor(_PrinterSensor):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._take()

    def _take(self) -> None:
        now = self._now()
        self._shown = None if now is None else round(now)
        self._was_available, self._shown_at = self.available, time.monotonic()

    def _now(self) -> float | None:
        return (self._printer() or {}).get(self.field)

    @property
    def native_value(self):
        return self._shown

    @callback
    def _handle_coordinator_update(self) -> None:
        shown = self._shown
        moved = _moved(shown if shown is None else float(shown), self._now())
        if self.available == self._was_available and not (
                moved and time.monotonic() - self._shown_at >= TEMPERATURE_S):
            return
        self._take()
        super()._handle_coordinator_update()


class NozzleSensor(_TemperatureSensor):
    key, field = "nozzle", "nozzle_c"


class BedSensor(_TemperatureSensor):
    key, field = "bed", "bed_c"


class StageSensor(_PrinterSensor):
    """What the printer is doing inside its state: levelling, heating, changing filament."""
    key, field = "stage", "stage"

    @property
    def native_value(self):
        # A printer that is printing always has one (protocol.stage_of).
        return (self._printer() or {}).get("stage") or "Idle"


class FailureDetectionSensor(_PrinterSensor):
    """Print failure detection in a word, with what it last saw.

    off, idle, watching, looking, basic (no brAIn: the free checks only),
    unsure (the last look could not tell; it looks again three layers on,
    unless a planned look comes first), warning, failure, covered, dark,
    frozen, no_camera. Never unavailable,
    for StatusSensor's reason: why it is not watching is the attribute.
    """
    key = "failure_detection"

    @property
    def available(self) -> bool:
        return True

    def _watch(self) -> dict:
        return (self._printer() or {}).get("failure_detection") or {}

    @property
    def native_value(self):
        if not (self.coordinator.data or {}).get("available"):
            return "unknown"
        return self._watch().get("status") or "off"

    @property
    def extra_state_attributes(self) -> dict:
        watch = self._watch()
        alert = watch.get("alert") or {}
        last = watch.get("last") or {}
        nxt = watch.get("next") or {}
        blind = watch.get("blind") or {}
        attrs = {
            "sentence": watch.get("sentence"),
            "mode": watch.get("mode"), "sensitivity": watch.get("sensitivity"),
            "plate": (watch.get("plate") or {}).get("state"),
            "camera_view": watch.get("view"),
            "brain": (watch.get("brain") or {}).get("sentence"),
            "looks_used": (watch.get("looks") or {}).get("used"),
            "looks_budget": (watch.get("looks") or {}).get("budget"),
            "next_look_layer": nxt.get("layer"), "next_look_reason": nxt.get("reason"),
            "plan_source": (watch.get("plan") or {}).get("source"),
            "last_look_layer": last.get("layer"), "last_look": last.get("summary"),
            "last_look_decision": last.get("decision"),
            "last_look_confidence": last.get("confidence"),
            # What to do about the newest look that could not see: the same
            # words the panel's blind box says (watcher.blind_advice).
            "blind_advice": blind.get("advice"), "blind_cause": blind.get("cause"),
            "alert_id": alert.get("id") if alert.get("open") else None,
            "alert_level": alert.get("level") if alert.get("open") else None,
            "alert": alert.get("summary") if alert.get("open") else None,
            "alert_paused": alert.get("paused") if alert.get("open") else None,
            # Not `bruh_bambu_printer`: that is the mark the cards find a
            # printer's Status sensor by, and this is not one.
            "bruh_bambu_detection": self._pid,
        }
        return {k: v for k, v in attrs.items() if v is not None}


SENSORS = (StatusSensor, StageSensor, ProgressSensor, RemainingSensor, NozzleSensor, BedSensor,
           FailureDetectionSensor)
