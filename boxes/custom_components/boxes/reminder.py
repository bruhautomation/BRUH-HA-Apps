"""The morning reminder: what is due today and what is overdue, sent once a
day to the phones chosen under Configure. A day with nothing to say sends
nothing.
"""

from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import CONF_HOST, CONF_REMIND, CONF_REMIND_AT, CONF_REMIND_TO, DEFAULT_REMIND_AT
from .coordinator import BoxesCoordinator

_LOGGER = logging.getLogger(__name__)

# Notify services that are not somebody's phone or speaker.
NOT_TARGETS = {"notify", "send_message", "persistent_notification"}
NAMED = 6


def targets(hass: HomeAssistant) -> list[str]:
    """What a reminder can go to: each notify service, and each notify entity."""
    services = (f"notify.{name}" for name in hass.services.async_services_for_domain("notify")
                if name not in NOT_TARGETS)
    return sorted({*services, *hass.states.async_entity_ids("notify")})


def words(data: dict) -> str:
    """The message, or nothing when there is nothing to say."""
    today = data["today"]
    parts = []
    for title, list_ in (
        ("Due today", [b for b in data["open"] if b["date"] == today]),
        ("Overdue", [b for b in data["open"] if b["overdue"]]),
    ):
        if not list_:
            continue
        more = f" and {len(list_) - NAMED} more" if len(list_) > NAMED else ""
        parts.append(f"{title}: {', '.join(b['text'] for b in list_[:NAMED])}{more}.")
    return "\n".join(parts)


async def send(hass: HomeAssistant, entry: ConfigEntry, coordinator: BoxesCoordinator) -> None:
    await coordinator.async_refresh()
    if not coordinator.last_update_success:
        _LOGGER.warning("No Boxes reminder today: the app did not answer")
        return
    message = words(coordinator.data)
    if not message:
        return
    # The app's page is at its slug, which is its hostname with underscores.
    page = "/" + str(entry.data.get(CONF_HOST, "")).replace("-", "_")
    for target in entry.options.get(CONF_REMIND_TO) or []:
        data = {"title": "Boxes", "message": message}
        name = target.removeprefix("notify.")
        try:
            if hass.states.get(target) is not None:
                await hass.services.async_call(
                    "notify", "send_message", {**data, ATTR_ENTITY_ID: target}, blocking=True)
            else:
                if name.startswith("mobile_app_"):
                    data["data"] = {"url": page, "clickAction": page, "tag": "boxes"}
                await hass.services.async_call("notify", name, data, blocking=True)
        except (HomeAssistantError, ValueError) as err:
            # One phone that is gone does not cost the others their reminder.
            _LOGGER.warning("The Boxes reminder did not reach %s: %s", target, err)


def start(hass: HomeAssistant, entry: ConfigEntry, coordinator: BoxesCoordinator) -> None:
    if not entry.options.get(CONF_REMIND) or not entry.options.get(CONF_REMIND_TO):
        return
    at = dt_util.parse_time(entry.options.get(CONF_REMIND_AT) or DEFAULT_REMIND_AT)

    async def fire(_now: datetime) -> None:
        await send(hass, entry, coordinator)

    entry.async_on_unload(
        async_track_time_change(hass, fire, hour=at.hour, minute=at.minute, second=at.second))
