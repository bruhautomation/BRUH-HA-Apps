"""The one device every entity hangs off."""
from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, ENTITY_IDS
from .coordinator import TaskManagerCoordinator


def when(epoch) -> str | None:
    """A time in the add-on's file, as an attribute carries it."""
    if not isinstance(epoch, (int, float)):
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="seconds")


class TaskManagerEntity(CoordinatorEntity[TaskManagerCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: TaskManagerCoordinator, entry: ConfigEntry,
                 key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # The id a NEW entity is registered with; one already in the entity
        # registry keeps its own (see __init__.migrate_entity_ids).
        self.entity_id = ENTITY_IDS.get(key)
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "BRUH Task Manager",
            "manufacturer": "BRUH Automation",
            "model": "Task manager",
        }

    @property
    def data(self) -> dict:
        return self.coordinator.data or {}
