"""The Repairs fixes: entity ids that come from an appliance's older name, and the restart an update waits on."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .entity_ids import async_check_entity_ids, async_rename_entity_ids
from .restart import ISSUE_ID as RESTART_ISSUE_ID

_LOGGER = logging.getLogger(__name__)


class RenameEntityIdsFlow(RepairsFlow):
    """Rename an appliance's entity ids to its current name, only once the owner confirms."""

    def __init__(self, serial: str, name: str) -> None:
        self._serial = serial
        self._name = name

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> FlowResult:
        if user_input is not None:
            async_rename_entity_ids(self.hass, self._serial)
            for entry in self.hass.config_entries.async_entries(DOMAIN):
                async_check_entity_ids(self.hass, entry.entry_id)
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"name": self._name},
        )


class RestartFlow(RepairsFlow):
    """Restart Home Assistant to load the update, once the owner confirms (brAIn's restart notice does the same)."""

    def __init__(self, placeholders: dict[str, str]) -> None:
        self._placeholders = placeholders

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> FlowResult:
        if user_input is not None:
            try:
                await self.hass.services.async_call("homeassistant", "restart")
            except Exception:  # noqa: BLE001 - the next check raises the notice again
                # Finishing the flow removes the issue; while the copies still
                # differ, async_check_restart puts it back within RESTART_CHECK.
                _LOGGER.exception("Could not restart Home Assistant")
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders=self._placeholders,
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    placeholders = (issue.translation_placeholders if issue else None) or {}
    if issue_id == RESTART_ISSUE_ID:
        return RestartFlow(dict(placeholders))
    return RenameEntityIdsFlow(str((data or {}).get("serial") or ""), placeholders.get("name", ""))
