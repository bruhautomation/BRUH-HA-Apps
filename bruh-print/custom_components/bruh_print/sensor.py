"""Sensors reading the add-on's state mirror.

Four kinds, and the split is about what each one answers.

`sensor.bruh_print_printer` is the printer's name, so a dashboard can say
which LabelWriter is attached and an automation can notice when none is. Its
attributes carry the model's geometry, which is what tells a template whether
the second roll exists at all.

One sensor per roll, whose STATE is the estimated count and whose attributes
name the stock. The state is a number because that is what a gauge card and a
numeric-state trigger want — "warn me when the cryo roll is under 50" is the
whole reason these exist — and it is documented as an estimate everywhere it
appears, because nothing on a LabelWriter reports a real level.

`sensor.bruh_print_last_label` is what came out most recently, which is the
one thing you want on a wall dashboard beside the printer.

None of them goes unavailable when the add-on is stopped. They report it, in
words, and keep their attributes — an unavailable entity hides its attributes
in Home Assistant, so the reason would go with them.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import BruhPrintCoordinator

SIDES = ("left", "right")

TEMPLATE_KEYS = ("name", "stock", "any_label", "copies", "last_number")
FIELD_KEYS = ("key", "label", "default", "hint", "multiline", "optional", "days")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            add_entities: AddEntitiesCallback) -> None:
    coordinator: BruhPrintCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        PrinterSensor(coordinator, entry),
        LastLabelSensor(coordinator, entry),
        PrintedTodaySensor(coordinator, entry),
    ]
    entities.extend(RollSensor(coordinator, entry, side) for side in SIDES)
    add_entities(entities)


class _Base(CoordinatorEntity[BruhPrintCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: BruhPrintCoordinator,
                 entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "BRUH Print",
            "manufacturer": "BRUH Automation",
            "model": "Label printer",
        }

    @property
    def _data(self) -> dict:
        return self.coordinator.data or {}

    @property
    def _offline_reason(self) -> str:
        if self._data.get("available"):
            return ""
        return str(self._data.get("reason")
                   or "The BRUH Print add-on is not running.")


class PrinterSensor(_Base):
    _attr_name = "Printer"
    _attr_icon = "mdi:printer-pos"
    # The template list is for the Lovelace card to draw, not history to keep.
    _unrecorded_attributes = frozenset({"templates"})

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "printer")

    @property
    def native_value(self) -> str:
        if self._offline_reason:
            return "add-on stopped"
        printer = self._data.get("printer")
        if not printer:
            count = self._data.get("printer_count", 0)
            return "several — none chosen" if count > 1 else "none"
        return printer.get("name", "unknown")

    @property
    def extra_state_attributes(self) -> dict:
        printer = self._data.get("printer") or {}
        return {
            "reason": self._offline_reason,
            "connected": bool(printer) and not self._offline_reason,
            "printers_found": self._data.get("printer_count", 0),
            "two_rolls": bool(printer.get("twin")),
            "dots_across": printer.get("dots"),
            "printable_inches": printer.get("printable_in"),
            "serial": printer.get("serial", ""),
            "recognised": printer.get("recognised", True),
            "error": self._data.get("printer_error", ""),
            "add_on_version": self._data.get("version", ""),
            # The stock a text print lands on. The Lovelace card starts from
            # it and the Quick tab sets it, so both name the same roll.
            "text_prints_on": self._data.get("quick_stock", ""),
            # The saved templates and what the Lovelace card needs to draw
            # each one's form: its fields, its copies, the label it prints on
            # and where a numbered one last ended. A value the add-on does not
            # give is left out, which the card reads as not known.
            "templates": [
                {**{k: t[k] for k in TEMPLATE_KEYS if k in t},
                 "fields": [{k: f[k] for k in FIELD_KEYS if k in f}
                            for f in t.get("fields") or [] if isinstance(f, dict)]}
                for t in self._data.get("templates") or [] if isinstance(t, dict)],
        }


class RollSensor(_Base):
    """One bay's estimated remaining count."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "labels"
    _attr_icon = "mdi:roll"

    def __init__(self, coordinator, entry, side: str) -> None:
        super().__init__(coordinator, entry, f"roll_{side}")
        self._side = side
        self._attr_name = f"{side.title()} roll"

    @property
    def _roll(self) -> dict:
        return (self._data.get("rolls") or {}).get(self._side) or {}

    @property
    def available(self) -> bool:
        """A single-roll printer has no right bay, and an entity for one is a
        number about something that does not exist.

        The left bay is always available — on a one-roll model it IS the
        printer — so only the right one can disappear, and only once we have
        actually seen a printer that says it has one roll.
        """
        if self._side == "left":
            return True
        printer = self._data.get("printer")
        return not printer or bool(printer.get("twin"))

    @property
    def native_value(self) -> int | None:
        # Unknown, not 0, when the panel is not counting.
        if self._roll.get("remaining") is None:
            return None
        return int(self._roll["remaining"])

    @property
    def extra_state_attributes(self) -> dict:
        stock_id = self._roll.get("stock", "")
        stock = (self._data.get("stocks") or {}).get(stock_id) or {}
        changed = self._roll.get("changed_at") or 0
        return {
            "loaded": bool(self._roll.get("loaded")),
            "stock": stock_id,
            "stock_name": stock.get("name", ""),
            "size": stock.get("label", ""),
            "changed": (datetime.fromtimestamp(changed, timezone.utc).isoformat()
                        if changed else None),
            "note": self._roll.get("note", ""),
            "estimate": "Counted from prints, not reported by the printer.",
            # The add-on's own answer, so the card and the panel agree.
            "low": bool(self._roll.get("low")),
            "reason": self._offline_reason,
        }


class LastLabelSensor(_Base):
    _attr_name = "Last label"
    _attr_icon = "mdi:label"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "last_label")

    @property
    def native_value(self) -> str:
        last = self._data.get("last_print") or {}
        # Truncated because a sensor state over 255 characters is refused by
        # Core outright, and a label's title is whatever somebody typed.
        return (last.get("title") or "nothing yet")[:255]

    @property
    def extra_state_attributes(self) -> dict:
        last = self._data.get("last_print") or {}
        at = last.get("at") or 0
        return {
            "at": (datetime.fromtimestamp(at, timezone.utc).isoformat()
                   if at else None),
            "copies": last.get("copies", 0),
            "side": last.get("side", ""),
            "stock": last.get("stock", ""),
            "template": last.get("template", ""),
            "source": last.get("source", ""),
            "entry_id": last.get("id", ""),
            "reason": self._offline_reason,
        }


class PrintedTodaySensor(_Base):
    """Labels since midnight in Home Assistant's time zone.

    Counted here from when each came out, on every read of the state file
    (every few seconds), so it goes to 0 at midnight with nothing printed and
    with the add-on stopped too.
    """

    _attr_name = "Printed today"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "labels"
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "printed_today")

    @property
    def native_value(self) -> int:
        lately = self._data.get("printed_lately")
        if lately is None:
            # The state file of an add-on from before the times were in it.
            return int(self._data.get("printed_today", 0) or 0)
        start = dt_util.start_of_local_day()
        end = dt_util.start_of_local_day(start.date() + timedelta(days=1))
        return sum(n for at, n in lately
                   if start.timestamp() <= at < end.timestamp())
