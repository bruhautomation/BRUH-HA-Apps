"""The next cook's preset, and the oven's mode, convection and level for it.

Every select here sets what the next cook will be. None starts one: Cook (or
brAIn's start) does that.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import BrevilleConfigEntry
from .appliance import (
    CONVECTION_ALL,
    MODEL_BOV950,
    OVEN_MODES,
    BroilLevel,
    OvenMode,
    OvenModeType,
    SlowCookLevel,
    oven_mode_defaults,
)
from .const import DOMAIN
from .entity import BrevilleEntity, async_add_appliance_entities
from .presets import BUILTIN_PRESETS, Preset, PresetError, preset_fits
from .services import presets_like

PARALLEL_UPDATES = 0

LEVEL_OPTIONS = {
    OvenModeType.BROIL: {"low": BroilLevel.LOW, "medium": BroilLevel.MEDIUM, "high": BroilLevel.HIGH},
    OvenModeType.SLOW_COOK: {"low": SlowCookLevel.LOW, "high": SlowCookLevel.HIGH},
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrevilleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_appliance_entities(
        entry,
        async_add_entities,
        lambda coordinator, appliance: [
            PresetSelect(coordinator, appliance, "preset"),
            *(
                [
                    OvenModeSelect(coordinator, appliance, "oven_mode"),
                    ConvectionSelect(coordinator, appliance, "convection"),
                    LevelSelect(coordinator, appliance, "level"),
                ]
                if appliance.model == MODEL_BOV950
                else []
            ),
        ],
    )


class PresetSelect(BrevilleEntity, SelectEntity):
    """Fills in the next cook's settings from a preset, as the panel's preset list does.

    It never starts a cook: picking one sets Target temperature and Cook time
    (and, for the oven, the mode and its settings), and Cook starts it. The
    options are the built-in presets that fit this appliance (by id, named in
    the translations) and the saved ones (by name). The current option is the
    preset the next cook's settings exactly are, so it clears by itself when a
    setting is changed by hand. Like the settings numbers it stays usable while
    the appliance is offline (the settings are kept here and sent at the
    start), and not while a cook is open: the panel refuses that too.
    """

    control = True

    def __init__(self, coordinator, appliance, key: str) -> None:
        super().__init__(coordinator, appliance, key)
        # The saved presets: the panel's own list, loaded when this is added.
        self._custom: list[Preset] = []

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Lazily: panel_api imports the platforms' package.
        from .panel_api import _panel_data

        self._custom = await _panel_data(self.hass).async_custom()

    def _presets(self) -> list[tuple[str, Preset]]:
        out: dict[str, Preset] = {}
        for preset in (*BUILTIN_PRESETS, *self._custom):
            if preset_fits(preset, self.appliance.model):
                out.setdefault(preset.id if preset.builtin else preset.name or preset.id, preset)
        return list(out.items())

    @property
    def available(self) -> bool:
        if self.coordinator.cook_open(self.appliance):
            return False
        return self.appliance.on_account

    @property
    def options(self) -> list[str]:
        return [option for option, _ in self._presets()]

    @property
    def current_option(self) -> str | None:
        presets = self._presets()
        exact, _ = presets_like(self.hass, self.appliance, (p for _, p in presets))
        return next((option for option, preset in presets if preset is exact), None)

    async def async_select_option(self, option: str) -> None:
        if self.coordinator.cook_open(self.appliance):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="stop_cook_first"
            )
        preset = dict(self._presets()).get(option)
        if preset is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_preset",
                translation_placeholders={"preset": option},
            )
        try:
            self.coordinator.apply_preset(self.appliance, preset)
        except PresetError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="preset_does_not_fit",
                translation_placeholders={"preset": option, "error": str(err)},
            ) from err


class OvenSettingSelect(BrevilleEntity, SelectEntity, RestoreEntity):
    control = True

    @property
    def mode(self) -> OvenMode | None:
        """The mode whose options apply: the running one, else the selected one."""
        status = self.appliance.status
        if status.active and (running := status.cook_mode or status.mode) in OVEN_MODES:
            return OVEN_MODES[running]
        return OVEN_MODES.get(self.appliance.settings.mode or "")

    def _ensure_idle(self) -> None:
        if self.appliance.status.active:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="stop_cook_first"
            )

    def _changed(self) -> None:
        self.coordinator.keep_settings(self.appliance)
        self.coordinator.async_update_listeners()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if (
            last
            and last.state in self.options
            and self.coordinator.may_restore_settings(self.appliance)
        ):
            self._restore(last.state)
            self.coordinator.keep_settings(self.appliance)

    def _restore(self, option: str) -> None:
        raise NotImplementedError


class OvenModeSelect(OvenSettingSelect):
    _attr_options = list(OVEN_MODES)

    @property
    def current_option(self) -> str | None:
        status = self.appliance.status
        if status.active:
            # Keeping warm after a cook, the cook's own mode.
            mode = status.cook_mode or status.mode
            return mode if mode in OVEN_MODES else None
        return self.appliance.settings.mode

    async def async_select_option(self, option: str) -> None:
        self._ensure_idle()
        settings = self.appliance.settings
        defaults = oven_mode_defaults(OVEN_MODES[option])
        defaults.auto_start_timer = settings.auto_start_timer
        defaults.keep_warm = settings.keep_warm
        self.appliance.settings = defaults
        self._changed()

    def _restore(self, option: str) -> None:
        # Only the mode: the restored temperature and time stay as they were.
        self.appliance.settings.mode = option


class ConvectionSelect(OvenSettingSelect):
    @property
    def options(self) -> list[str]:
        mode = self.mode
        return list(mode.convection_allowed) if mode else list(CONVECTION_ALL)

    @property
    def current_option(self) -> str | None:
        status = self.appliance.status
        if status.active:
            return status.convection
        return self.appliance.settings.convection

    async def async_select_option(self, option: str) -> None:
        self._ensure_idle()
        self.appliance.settings.convection = option
        self._changed()

    def _restore(self, option: str) -> None:
        self.appliance.settings.convection = option


class LevelSelect(OvenSettingSelect):
    """Broil intensity or slow-cook level, depending on the mode."""

    @property
    def _levels(self) -> dict[str, int]:
        mode = self.mode
        return LEVEL_OPTIONS.get(mode.type, {}) if mode else {}

    @property
    def applies(self) -> bool:
        return bool(self._levels)

    @property
    def available(self) -> bool:
        return self.applies and super().available

    @property
    def options(self) -> list[str]:
        return list(self._levels) or ["low", "medium", "high"]

    @property
    def current_option(self) -> str | None:
        status = self.appliance.status
        # The running cook's level when the oven reports it, else the next cook's.
        level = status.level if status.active and status.level else self.appliance.settings.level
        return next((name for name, value in self._levels.items() if value == level), None)

    async def async_select_option(self, option: str) -> None:
        self._ensure_idle()
        self.appliance.settings.level = int(self._levels[option])
        self._changed()

    def _restore(self, option: str) -> None:
        if option in self._levels:
            self.appliance.settings.level = int(self._levels[option])
