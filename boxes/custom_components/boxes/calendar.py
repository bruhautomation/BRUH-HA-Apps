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
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .entity import BoxesEntity

_UNITS = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}
_WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([BoxesCalendar(hass.data[DOMAIN][entry.entry_id], "calendar")])


def _event(box: dict) -> CalendarEvent:
    day = date.fromisoformat(box["date"])
    return CalendarEvent(
        start=day,
        end=day + timedelta(days=1) if day < date.max else day,
        summary=box["text"],
        description=box.get("notes") or None,
        location=box.get("area") or None,
        uid=box["id"],
    )


def _day(start: date | datetime) -> date:
    return dt_util.as_local(start).date() if isinstance(start, datetime) else start


def _repeat(rrule: str | None, start: date) -> dict | None:
    """An event's repeat as a box's. A box repeats on its own date's day and
    for good, so a rule that says more than that is refused, not trimmed."""
    if not rrule:
        return None
    rule = dict(part.partition("=")[::2] for part in rrule.upper().removeprefix("RRULE:").split(";") if part)
    unit, every = _UNITS.get(rule.pop("FREQ", "")), rule.pop("INTERVAL", "1")
    rule.pop("WKST", None)
    own_day = {
        "week": {"BYDAY": _WEEKDAYS[start.weekday()]},
        "month": {"BYMONTHDAY": str(start.day)},
        "year": {"BYMONTH": str(start.month), "BYMONTHDAY": str(start.day)},
    }.get(unit, {})
    if not unit or not every.isdigit() or not 1 <= int(every) <= 365 or not rule.items() <= own_day.items():
        raise HomeAssistantError(
            "A box repeats every so many days, weeks, months or years, on the day of its "
            "own date, and with no end. Choose a repeat like that."
        )
    return {"every": int(every), "unit": unit, "from": "due"}


class BoxesCalendar(BoxesEntity, CalendarEntity):
    _attr_name = None
    _attr_translation_key = "calendar"
    _attr_supported_features = (
        CalendarEntityFeature.CREATE_EVENT
        | CalendarEntityFeature.UPDATE_EVENT
        | CalendarEntityFeature.DELETE_EVENT
    )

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
        start = _day(kwargs["dtstart"])
        await self.coordinator.act("add", {
            "text": kwargs.get("summary"),
            "date": start.isoformat(),
            "notes": kwargs.get("description") or "",
            "area": kwargs.get("location") or "",
            "repeat": _repeat(kwargs.get("rrule"), start),
        })

    async def async_update_event(
        self,
        uid: str,
        event: dict[str, Any],
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        start = _day(event["dtstart"])
        change: dict[str, Any] = {"text": event.get("summary"), "date": start.isoformat()}
        for ours, theirs in (("notes", "description"), ("area", "location")):
            if theirs in event:
                change[ours] = event[theirs] or ""
        # An event does not say that its box repeats, so one with no repeat
        # leaves the box's own as it is.
        if event.get("rrule"):
            change["repeat"] = _repeat(event["rrule"], start)
        await self.coordinator.act("update", {"box": uid, **change})

    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        await self.coordinator.act("delete", {"box": uid})
