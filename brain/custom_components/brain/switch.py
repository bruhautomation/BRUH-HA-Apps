"""The **Claude connector** switch: whether Claude can reach brAIn's tools.

One switch on the brAIn System device, off until someone turns it on. On,
`/api/brain/mcp` lets a Home Assistant administrator's Claude (claude.ai,
Claude Duet, Claude Desktop) use brAIn's tools through a custom connector;
off, that door refuses every request and the sessions already open are
ended. It is an ordinary switch, so an automation can keep it on only while
nobody is home, and the logbook shows when it changed. brAIn's ⚙ › Features
shows it as **Claude connector** and presses this same entity through Core
(the panel's `POST /api/claude-connector`), so there is one state.

It remembers its state over a restart (the person's choice outlives the
process), and a house that never turns it on never has the door open.
"""
from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .connector import ON_KEY, async_close_sessions, async_register
from .const import CONNECTOR_URL, DOMAIN, ENTRY_TYPE_INSIGHT

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """One switch in all, on the agent entry that owns the brAIn System device."""
    from . import entry_type  # local import: avoid cycle

    if entry_type(config_entry) == ENTRY_TYPE_INSIGHT:
        return
    # Account-wide, like the Run-checks button beside it: one add-on, one
    # door. The flag pair is cleared on unload so a reload brings it back.
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("_connector_switch_added"):
        return
    domain_data["_connector_switch_added"] = True
    domain_data["_connector_switch_entry"] = config_entry.entry_id
    async_register(hass)
    async_add_entities([BrainClaudeConnectorSwitch()])


class BrainClaudeConnectorSwitch(SwitchEntity, RestoreEntity):
    """On: Claude may use brAIn's tools through the custom connector."""

    _attr_has_entity_name = True
    _attr_name = "Claude connector"
    _attr_icon = "mdi:connection"
    _attr_unique_id = f"{DOMAIN}_claude_connector"
    _attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, "system_health")},
        name="brAIn System",
        manufacturer="BRUH Automation",
        model="brAIn add-on",
    )
    _attr_extra_state_attributes = {"path": CONNECTOR_URL}

    def __init__(self) -> None:
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._set(last is not None and last.state == "on")

    async def async_will_remove_from_hass(self) -> None:
        # An unloaded switch is a closed door, until it is set up again
        # and restores what the person chose.
        self.hass.data.setdefault(DOMAIN, {})[ON_KEY] = False
        await super().async_will_remove_from_hass()

    def _set(self, on: bool) -> None:
        self._attr_is_on = on
        self.hass.data.setdefault(DOMAIN, {})[ON_KEY] = on

    async def async_turn_on(self, **kwargs) -> None:
        self._set(True)
        _LOGGER.info("brAIn's Claude connector is on")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self._set(False)
        self.async_write_ha_state()
        _LOGGER.info("brAIn's Claude connector is off")
        await async_close_sessions(self.hass)
