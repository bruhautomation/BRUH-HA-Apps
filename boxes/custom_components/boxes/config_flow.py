"""Config flow — one entry, set up from the app's discovery tile."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_HOST,
    CONF_PORT,
    CONF_REMIND,
    CONF_REMIND_AT,
    CONF_REMIND_TO,
    DEFAULT_PORT,
    DEFAULT_REMIND_AT,
    DOMAIN,
)
from .reminder import targets


class BoxesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Single instance: one app, one list."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BoxesOptionsFlow(dict(config_entry.options))

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(
                title="Boxes",
                data={CONF_HOST: user_input[CONF_HOST].strip(), CONF_PORT: int(user_input[CONF_PORT])},
            )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default="local-boxes"): str,
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                }
            ),
        )

    async def async_step_hassio(self, discovery_info) -> ConfigFlowResult:
        """The app announced itself, with the hostname Core reaches it by."""
        config = getattr(discovery_info, "config", None) or {}
        host = str(config.get(CONF_HOST) or "")
        port = int(config.get(CONF_PORT) or DEFAULT_PORT)
        await self.async_set_unique_id(DOMAIN)
        # An app reinstalled from another repository has a new hostname;
        # the entry follows it rather than calling the old one for ever.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})
        self._discovered = {CONF_HOST: host, CONF_PORT: port}
        self.context["title_placeholders"] = {"name": "BRUH Boxes"}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="hassio_confirm")
        return self.async_create_entry(title="Boxes", data=self._discovered)


class BoxesOptionsFlow(OptionsFlow):
    """The morning reminder: on or off, when, and to whom."""

    def __init__(self, now: dict[str, Any]) -> None:
        self._now = now

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_REMIND] or user_input.get(CONF_REMIND_TO):
                return self.async_create_entry(data=user_input)
            errors[CONF_REMIND_TO] = "nobody"
            self._now = user_input
        chosen = self._now.get(CONF_REMIND_TO) or []
        # A phone that is away right now stays on the list it was chosen on.
        options = sorted({*targets(self.hass), *chosen})
        return self.async_show_form(
            step_id="init",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_REMIND, default=self._now.get(CONF_REMIND, False)): bool,
                    vol.Required(
                        CONF_REMIND_AT, default=self._now.get(CONF_REMIND_AT, DEFAULT_REMIND_AT)
                    ): selector.TimeSelector(),
                    vol.Optional(CONF_REMIND_TO, default=chosen): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
        )
