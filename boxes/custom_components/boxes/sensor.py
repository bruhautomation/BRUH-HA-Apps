"""Boxes' numbers, and the lists its cards draw.

The lists are kept out of the recorder: a database row for every edit of
every open box would be history nobody asked for.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ATTR_KIND, DOMAIN
from .entity import BoxesEntity

# As many boxes as a card shows. A card may be for one label, so it is that
# many of all of them and that many of each label.
MAX_LISTED = 30


def _listed(boxes: list[dict]) -> list[dict]:
    seen: Counter[str] = Counter()
    out = []
    for place, box in enumerate(boxes):
        seen[box["label"]] += 1
        if place < MAX_LISTED or (box["label"] and seen[box["label"]] <= MAX_LISTED):
            out.append(box)
    return out


def _totals(boxes: list[dict]) -> dict[str, float]:
    """Planned hours and cost of every box, for a card that lists only some."""
    return {key: round(sum(b[key] or 0 for b in boxes), 2) for key in ("hours", "cost")}


def _row(box: dict) -> dict[str, Any]:
    keys = ("id", "text", "date", "progress", "hours", "cost", "label", "color", "overdue")
    row = {k: box[k] for k in keys}
    if box.get("completed_date"):
        row["completed_date"] = box["completed_date"]
    if box.get("steps"):
        row["steps"] = [sum(s["done"] for s in box["steps"]), len(box["steps"])]
    return row


@dataclass(frozen=True, kw_only=True)
class BoxesSensorDescription(SensorEntityDescription):
    # None from it is an app too old to send that list.
    listed: Callable[[dict], list[dict] | None] | None = None


SENSORS = (
    BoxesSensorDescription(
        key="open",
        state_class=SensorStateClass.MEASUREMENT,
        listed=lambda d: [b for b in d["open"] if not b["active"]],
    ),
    BoxesSensorDescription(
        key="active", state_class=SensorStateClass.MEASUREMENT, listed=lambda d: d["active"]
    ),
    BoxesSensorDescription(
        key="due_today",
        state_class=SensorStateClass.MEASUREMENT,
        listed=lambda d: [b for b in d["open"] if b["date"] == d["today"]],
    ),
    BoxesSensorDescription(
        key="overdue",
        state_class=SensorStateClass.MEASUREMENT,
        listed=lambda d: [b for b in d["open"] if b["overdue"]],
    ),
    BoxesSensorDescription(
        key="done_this_month",
        state_class=SensorStateClass.MEASUREMENT,
        listed=lambda d: d.get("done_this_month"),
    ),
    BoxesSensorDescription(
        key="hours_to_go",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    BoxesSensorDescription(key="cost_to_go", device_class=SensorDeviceClass.MONETARY),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(BoxesSensor(coordinator, description) for description in SENSORS)


class BoxesSensor(BoxesEntity, SensorEntity):
    entity_description: BoxesSensorDescription
    _unrecorded_attributes = frozenset(
        {"items", "items_shown", "items_total", "labels", "label_counts", "totals", "label_totals"}
    )

    def __init__(self, coordinator, description: BoxesSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def native_value(self) -> float | int | None:
        return (self.coordinator.data or {}).get("counts", {}).get(self.entity_description.key)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.device_class == SensorDeviceClass.MONETARY:
            return (self.coordinator.data or {}).get("currency") or self.hass.config.currency
        return self.entity_description.native_unit_of_measurement

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data, listed = self.coordinator.data, self.entity_description.listed
        out: dict[str, Any] = {ATTR_KIND: self.entity_description.key}
        boxes = listed(data) if data and listed else None
        if boxes is not None:
            out["items"] = [_row(b) for b in _listed(boxes)]
            if len(out["items"]) < len(boxes):
                out.update(items_shown=len(out["items"]), items_total=len(boxes))
        if data and self.entity_description.key == "open":
            out["labels"] = data["labels"]
            by_label: dict[str, list[dict]] = {}
            for box in data["open"]:
                if box["label"]:
                    by_label.setdefault(box["label"], []).append(box)
            out["label_counts"] = {name: len(boxes) for name, boxes in by_label.items()}
            out["totals"] = _totals(data["open"])
            out["label_totals"] = {name: _totals(boxes) for name, boxes in by_label.items()}
        return out
