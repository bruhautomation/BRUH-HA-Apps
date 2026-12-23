"""The boxes with a due date, as all-day events on a calendar."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .entity import BoxesEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([BoxesCalendar(hass.data[DOMAIN][entry.entry_id], "calendar")])


def _event(box: dict) -> CalendarEvent:
    day = date.fromisoformat(box["date"])
    return CalendarEvent(
        start=day,
        end=day + timedelta(days=1),
        summary=box["text"],
        description=box.get("notes") or None,
        location=box.get("area") or None,
        uid=box["id"],
    )


class BoxesCalendar(BoxesEntity, CalendarEntity):
    _attr_name = None
    _attr_translation_key = "calendar"
    _attr_supported_features = CalendarEntityFeature.CREATE_EVENT

    @property
    def event(self) -> CalendarEvent | None:
        """Today's box, or the next one. An overdue box is not coming up."""
        today = dt_util.now().date().isoformat()
        return next((_event(b) for b in self.boxes if b["date"] and b["date"] >= today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        # end_date is not itself in the range: midnight on the 1st asks for
        # events up to and including the last of the month before.
        first = dt_util.as_local(start_date).date().isoformat()
        last = (dt_util.as_local(end_date) - timedelta(microseconds=1)).date().isoformat()
        return [_event(b) for b in self.boxes if b["date"] and first <= b["date"] <= last]

    async def async_create_event(self, **kwargs: Any) -> None:
        start = kwargs["dtstart"]
        if isinstance(start, datetime):
            start = dt_util.as_local(start).date()
        await self.coordinator.act("add", {
            "text": kwargs.get("summary"),
            "date": start.isoformat(),
            "notes": kwargs.get("description") or "",
            "area": kwargs.get("location") or "",
        })
