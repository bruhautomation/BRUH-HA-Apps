"""The services brAIn drives the appliances with.

`start_cook` (from upstream) targets an appliance's Cook switch, which suits
an automation and not a conversation: somebody says "the Joule" or "the
oven", not `switch.kitchen_joule_cook`. These name the appliance instead
(its name, device id or serial; left out when the account has only one),
answer with what happened in words brAIn can repeat, and raise on every
refusal, so a refused start can never read as a started one. Every rule the
entities keep applies here too: untested models are monitor-only unless the
options allow control, a running oven cook can't be changed, and stopping
is never refused while the appliance can be reached.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util.unit_conversion import TemperatureConverter

from .appliance import (
    CONVECTION_ALL,
    MODEL_BOV950,
    MODELS,
    OVEN_MODES,
    WAITING_STATES,
    CookSettings,
    CookState,
    bov950_phase,
    oven_mode_defaults,
    temp_limits,
)
from .const import (
    ATTR_AUTO_START_TIMER,
    ATTR_CONVECTION,
    ATTR_DURATION,
    ATTR_KEEP_WARM,
    ATTR_LEVEL,
    ATTR_MODE,
    ATTR_TEMPERATURE,
    DOMAIN,
)
from .presets import fold_name

if TYPE_CHECKING:
    from .coordinator import Appliance, BrevilleCoordinator
    from .presets import Preset

SERVICE_GET_STATUS = "get_status"
SERVICE_GET_PRESETS = "get_presets"
SERVICE_START = "start"
SERVICE_STOP = "stop"
SERVICE_CONTINUE = "continue_cook"

ATTR_APPLIANCE = "appliance"
ATTR_PRESET = "preset"

APPLIANCE_SCHEMA = vol.Schema({vol.Optional(ATTR_APPLIANCE): cv.string})
START_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_APPLIANCE): cv.string,
        vol.Optional(ATTR_PRESET): cv.string,
        vol.Optional(ATTR_TEMPERATURE): vol.Coerce(float),
        vol.Optional(ATTR_DURATION): cv.positive_time_period,
        vol.Optional(ATTR_MODE): vol.In(list(OVEN_MODES)),
        vol.Optional(ATTR_CONVECTION): vol.In(list(CONVECTION_ALL)),
        vol.Optional(ATTR_LEVEL): vol.In(["low", "medium", "high"]),
        vol.Optional(ATTR_AUTO_START_TIMER): cv.boolean,
        vol.Optional(ATTR_KEEP_WARM): cv.boolean,
    }
)


def start_settings(
    hass: HomeAssistant, appliance: Appliance, options: dict[str, Any]
) -> CookSettings:
    """The settings a start with these options cooks with.

    Left-out options come from the appliance's settings, or from the mode's
    defaults when a mode is given (apart from the timer and keep-warm
    choices, which are the person's rather than the mode's).
    """
    # Lazily: select imports the package, which imports this module.
    from .select import LEVEL_OPTIONS

    settings = replace(appliance.settings)
    if (mode := options.get(ATTR_MODE)) is not None:
        if appliance.model != MODEL_BOV950:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="mode_oven_only"
            )
        defaults = oven_mode_defaults(OVEN_MODES[mode])
        defaults.auto_start_timer = settings.auto_start_timer
        defaults.keep_warm = settings.keep_warm
        settings = defaults
    if (temperature := options.get(ATTR_TEMPERATURE)) is not None:
        settings.temperature_c = TemperatureConverter.convert(
            temperature,
            hass.config.units.temperature_unit,
            UnitOfTemperature.CELSIUS,
        )
    if (duration := options.get(ATTR_DURATION)) is not None:
        settings.duration_s = (
            int(duration.total_seconds()) if isinstance(duration, timedelta) else int(duration)
        )
    if (convection := options.get(ATTR_CONVECTION)) is not None:
        settings.convection = convection
    if (level := options.get(ATTR_LEVEL)) is not None:
        oven_mode = OVEN_MODES.get(settings.mode or "")
        levels = LEVEL_OPTIONS.get(oven_mode.type, {}) if oven_mode else {}
        if level not in levels:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="level_not_for_mode",
                translation_placeholders={"level": level},
            )
        settings.level = int(levels[level])
    if ATTR_AUTO_START_TIMER in options:
        settings.auto_start_timer = options[ATTR_AUTO_START_TIMER]
    if ATTR_KEEP_WARM in options:
        settings.keep_warm = options[ATTR_KEEP_WARM]
    return settings


# -- finding the appliance ------------------------------------------------------


def _coordinators(hass: HomeAssistant) -> list[BrevilleCoordinator]:
    return [
        entry.runtime_data
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if getattr(entry, "runtime_data", None) is not None
    ]


def _device(hass: HomeAssistant, appliance: Appliance) -> dr.DeviceEntry | None:
    from .coordinator import device_for

    return device_for(hass, appliance.serial)


def appliance_name(hass: HomeAssistant, appliance: Appliance) -> str:
    """The name a person knows it by: theirs in Home Assistant, else the app's."""
    device = _device(hass, appliance)
    if device is not None and (device.name_by_user or device.name):
        return device.name_by_user or device.name
    return appliance.name or MODELS[appliance.model].product


def _all(hass: HomeAssistant) -> list[tuple[BrevilleCoordinator, Appliance]]:
    return [
        (coordinator, appliance)
        for coordinator in _coordinators(hass)
        for appliance in coordinator.appliances.values()
        if appliance.on_account
    ]


def find_appliance(
    hass: HomeAssistant, wanted: str | None
) -> tuple[BrevilleCoordinator, Appliance]:
    """One appliance, by name, device id, serial, product or kind.

    Nothing named and one appliance on every account: that one. Anything
    that matches none, or more than one, is refused with the names there
    are, so the caller can ask which.
    """
    found = _all(hass)
    if not found:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_appliances")
    names = ", ".join(sorted(appliance_name(hass, a) for _, a in found))
    if not wanted or not str(wanted).strip():
        if len(found) == 1:
            return found[0]
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="which_appliance",
            translation_placeholders={"names": names},
        )
    key = fold_name(wanted)
    exact, loose = [], []
    for coordinator, appliance in found:
        device = _device(hass, appliance)
        info = MODELS[appliance.model]
        ids = {fold_name(appliance.serial)}
        if device is not None:
            ids.add(fold_name(device.id))
        name = fold_name(appliance_name(hass, appliance))
        if key in ids or key == name:
            exact.append((coordinator, appliance))
        elif key in name or key in fold_name(info.product) or key == fold_name(info.kind.value):
            loose.append((coordinator, appliance))
    matches = exact or loose
    if len(matches) == 1:
        return matches[0]
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_appliance" if not matches else "which_appliance",
        translation_placeholders={"appliance": str(wanted), "names": names},
    )


# -- what an appliance is doing ---------------------------------------------------


def _temperature(hass: HomeAssistant, celsius: float | None) -> float | None:
    if celsius is None:
        return None
    value = TemperatureConverter.convert(
        celsius, UnitOfTemperature.CELSIUS, hass.config.units.temperature_unit
    )
    return round(value, 1)


def _minutes(seconds: int | None) -> int | None:
    return None if seconds is None else round(seconds / 60)


def _span(seconds: int) -> str:
    """A cook time in words: "45 min", "1 h 30 min", "48 h"."""
    hours, minutes = divmod(round(seconds / 60), 60)
    parts = [f"{hours} h"] if hours else []
    if minutes or not hours:
        parts.append(f"{minutes} min")
    return " ".join(parts)


def _degrees(hass: HomeAssistant, celsius: float | None) -> str:
    value = _temperature(hass, celsius)
    return "no set temperature" if value is None else f"{value:g} {hass.config.units.temperature_unit}"


def _same_cook(a: CookSettings, b: CookSettings) -> bool:
    """The same cook, apart from the timer and keep-warm switches a preset leaves alone.

    Temperatures within a tenth of a degree: a °F value set by hand and a
    preset's whole °F convert to °C by different routes.
    """
    if (a.temperature_c is None) != (b.temperature_c is None):
        return False
    if a.temperature_c is not None and abs(a.temperature_c - b.temperature_c) > 0.1:
        return False
    return ((a.duration_s or 0), a.mode, a.level, a.convection, a.frozen) == (
        (b.duration_s or 0), b.mode, b.level, b.convection, b.frozen
    )


def presets_like(
    hass: HomeAssistant, appliance: Appliance, presets: Iterable[Preset]
) -> tuple[Preset | None, list[Preset]]:
    """The preset the next cook's settings are exactly, and every timed one at its temperature.

    The second is for a cook with no timer: the presets that cook at that
    temperature say how long such a cook usually takes.
    """
    from .presets import PresetError, applied_settings, preset_fits

    fahrenheit = hass.config.units.temperature_unit == UnitOfTemperature.FAHRENHEIT
    current = appliance.settings
    exact: Preset | None = None
    timed: list[Preset] = []
    for preset in presets:
        if not preset_fits(preset, appliance.model):
            continue
        try:
            made = applied_settings(preset, appliance.model, current, fahrenheit=fahrenheit)
        except PresetError:
            continue
        if _same_cook(made, current):
            exact = exact or preset
        elif made.duration_s and _same_cook(made, replace(current, duration_s=made.duration_s)):
            timed.append(preset)
    return exact, timed


# What next_cook says first while the appliance cannot be reached.
OFFLINE_CANNOT_START = "It cannot start until it is back online."


def next_cook_summary(
    hass: HomeAssistant, appliance: Appliance, presets: Iterable[Preset] = (), *, online: bool = True
) -> tuple[str, str | None, str | None]:
    """What a start with the next cook's settings would do, the preset it matches, and a tip.

    The settings as Cook, the start service and the panel send them
    (`build_manual_steps`), so a timer left empty is said as no timer rather
    than left for the person to guess. The summary says only what this cook
    does. A sous vide cook with no timer gets every preset at its temperature,
    with its time, as a separate tip (None otherwise): one preset's time
    folded into the summary read as this cook's.

    Out of contact (`online` false) nothing can start: the summary says so
    first, the settings follow as what is set for later, and there is no tip,
    which would offer presets to start.
    """
    text, exact, tip = _next_cook(hass, appliance, presets)
    if not online:
        return f"{OFFLINE_CANNOT_START} Set for the next cook: {text}", exact, None
    return text, exact, tip


def _next_cook(
    hass: HomeAssistant, appliance: Appliance, presets: Iterable[Preset]
) -> tuple[str, str | None, str | None]:
    """next_cook_summary's text, matching preset and tip for an appliance that can start."""
    settings = appliance.settings
    exact, timed = presets_like(hass, appliance, presets)
    tip = None
    if appliance.model != MODEL_BOV950:
        degrees = _degrees(hass, settings.temperature_c)
        if not settings.duration_s:
            text = f"No timer: heats the water to {degrees} and holds it there until you stop it."
            if timed:
                listed = ", ".join(
                    f"{preset.spoken_name} ({_span(preset.settings['duration_s'])})" for preset in timed
                )
                tip = (
                    f"Tip: presets at {degrees}: {listed}. "
                    "Start one of them, or set a cook time, for a cook that ends by itself."
                )
        elif settings.auto_start_timer:
            text = (
                f"Heat the water to {degrees}, then cook for {_span(settings.duration_s)}: "
                "the timer starts once the water is up to temperature."
            )
        else:
            text = (
                f"Heat the water to {degrees} and wait for the food: the "
                f"{_span(settings.duration_s)} timer starts when Continue is pressed."
            )
    else:
        try:
            # What Cook sends: a temperature, level and time filled in and kept
            # to the mode's limits.
            phase = bov950_phase(settings)
        except ValueError:
            return "This oven mode cannot be started from Home Assistant: choose another mode first.", None, None
        mode = OVEN_MODES[settings.mode]
        what = mode.option.replace("_", " ").capitalize()
        if "temperatureCelsius" in phase:
            what += f" at {_degrees(hass, phase['temperatureCelsius'])}"
        else:
            from .panel_spec import LEVELS

            level = next(
                (name for name, value in LEVELS.get(mode.type, {}).items() if value == phase.get("level")),
                None,
            )
            if level:
                what += f" on {level}"
        text = f"{what} for {_span(phase['seconds'])}. The oven waits for Start to be pressed on its panel"
        if not mode.preheat:
            text += ", then the timer starts."
        elif settings.auto_start_timer:
            text += ", preheats, then starts the timer by itself."
        else:
            text += ", preheats, then waits for Continue before the timer starts."
        if phase["keepWarm"]:
            text += " When the time is up it keeps the food warm."
        else:
            text += " When the time is up it turns off."
    if exact is None:
        return text, None, tip
    return f"{text} These are the {exact.spoken_name} preset's settings.", exact.spoken_name, tip


def describe(
    hass: HomeAssistant,
    coordinator: BrevilleCoordinator,
    appliance: Appliance,
    presets: Iterable[Preset] = (),
) -> dict[str, Any]:
    """One appliance as brAIn reads it: what it is doing, and what the next cook would be."""
    from .coordinator import NEXT_COOK_CONTROLS, control_name, house_time, listed

    status = appliance.status
    online = coordinator.in_contact(appliance)
    summary, matching, tip = next_cook_summary(hass, appliance, presets, online=online)
    # The entities that set the next cook, named in the summary so a person
    # knows where to change it.
    setters = coordinator.controls(appliance, NEXT_COOK_CONTROLS)
    if setters:
        summary += f" Change it with {listed([control_name(e) for e in setters])}"
        if appliance.model != MODEL_BOV950 and any(e.key == "cook_time" for e in setters):
            summary += f" ({control_name(next(e for e in setters if e.key == 'cook_time'))} 0 is no timer)"
        summary += "."
    info = MODELS[appliance.model]
    settings = appliance.settings
    device = _device(hass, appliance)
    # An appliance out of contact keeps its last report on the status object (all
    # of it when only the cloud connection dropped); none of it is about now, so
    # none is reported: last_cook and offline_reason say what it was doing.
    live = online
    out: dict[str, Any] = {
        "name": appliance_name(hass, appliance),
        "device_id": device.id if device is not None else None,
        "product": info.product,
        "kind": info.kind.value,
        "online": online,
        "state": status.state.value if live else CookState.OFFLINE.value,
        # A cook is on the appliance (one an error stopped too); None: not known.
        "cooking": (status.cooking or status.cook_loaded) if live else None,
        "temperature_unit": hass.config.units.temperature_unit,
        "current_temperature": _temperature(hass, status.current_temp_c) if live else None,
        "target_temperature": _temperature(hass, status.target_temp_c) if live else None,
        "time_remaining_minutes": _minutes(status.time_remaining_s) if live else None,
        "ends_at": house_time(status.ends_at) if live else None,
        "preheat_percent": status.preheat_pct if live else None,
        "error": None if status.error == "none" else status.error,
        "control_allowed": coordinator.control_allowed(appliance),
        "can_change_running_cook": info.can_edit_cook,
        "waiting_for_continue": live and status.state in WAITING_STATES and status.active,
        "next_cook": {
            "temperature": _temperature(hass, settings.temperature_c),
            "duration_minutes": _minutes(settings.duration_s) or None,
            "auto_start_timer": settings.auto_start_timer,
            "settings_from": coordinator.settings_source(appliance),
            # What pressing Cook would do, in words, and the preset these settings are.
            "summary": summary,
            "matching_preset": matching,
            # Every preset at this temperature, for a cook with no timer that can
            # start now; None otherwise.
            "tip": tip,
            # The entities named in the summary.
            "set_by": [entity.entity_id for entity in setters],
        },
    }
    out["last_contact"] = house_time(appliance.last_contact)
    out["last_cook"] = coordinator.cook_summary(appliance)
    if (note := coordinator.cook_note(appliance)) is not None:
        out["last_cook_note"] = note
    if (report := coordinator.offline_report(appliance)) is not None:
        out["offline_cause"] = report["cause"]
        out["offline_since"] = report["since"]
        if report["not_seen_since"]:
            out["not_seen_since"] = report["not_seen_since"]
        out["offline_reason"] = report["text"]
        out["offline_to_try"] = report["to_try"]
    # Which controls are unavailable while it cannot be reached, and that they
    # come back: control_allowed is whether this model may be driven at all.
    out.update(coordinator.controls_report(appliance))
    if info.kind.value == "oven":
        out["mode"] = (status.cook_mode or status.mode) if live else None
        out["convection"] = status.convection if live else None
        out["door_open"] = status.door_open if live else None
        out["next_cook"].update(
            mode=settings.mode, convection=settings.convection, keep_warm=settings.keep_warm
        )
    return out


# -- the services -------------------------------------------------------------------


async def _custom_presets(hass: HomeAssistant) -> list[Any]:
    from .panel_api import _panel_data

    return await _panel_data(hass).async_custom()


async def _get_status(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    from .presets import BUILTIN_PRESETS

    presets = (*BUILTIN_PRESETS, *await _custom_presets(hass))
    if call.data.get(ATTR_APPLIANCE):
        found = find_appliance(hass, call.data[ATTR_APPLIANCE])
        return {"appliances": [describe(hass, *found, presets)]}
    return {"appliances": [describe(hass, c, a, presets) for c, a in _all(hass)]}


async def _get_presets(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    from .presets import BUILTIN_PRESETS, describe_preset, display_temperature, preset_fits

    unit = hass.config.units.temperature_unit
    fahrenheit = unit == UnitOfTemperature.FAHRENHEIT
    if call.data.get(ATTR_APPLIANCE):
        appliances = [find_appliance(hass, call.data[ATTR_APPLIANCE])[1]]
    else:
        appliances = [a for _, a in _all(hass)]
    out = []
    for preset in (*BUILTIN_PRESETS, *await _custom_presets(hass)):
        fits = [appliance_name(hass, a) for a in appliances if preset_fits(preset, a.model)]
        if not fits:
            continue
        settings = preset.settings
        out.append(
            {
                "id": preset.id,
                "name": preset.name or preset.id.replace("_", " "),
                "kind": preset.kind.value,
                "builtin": preset.builtin,
                # One line on the doneness or the food, with any safety note.
                "note": describe_preset(preset),
                # What the cook uses, in the house's unit: whole degrees for a built-in preset.
                "temperature": display_temperature(preset, fahrenheit),
                "temperature_unit": unit,
                "duration_minutes": _minutes(settings.get("duration_s")) or None,
                "mode": settings.get("mode"),
                "level": settings.get("level"),
                "fits": fits,
            }
        )
    return {"presets": out}


async def _preset_settings(
    hass: HomeAssistant, appliance: Appliance, wanted: str
) -> tuple[CookSettings, str]:
    """The settings the preset cooks with, and the preset's name."""
    from .presets import BUILTIN_PRESETS, PresetError, applied_settings, preset_fits

    key = fold_name(wanted)
    presets = (*BUILTIN_PRESETS, *await _custom_presets(hass))
    named = [p for p in presets if key in (fold_name(p.id), fold_name(p.name or p.id))]
    # An oven and a sous vide preset may share a name: the one this appliance cooks.
    preset = next((p for p in named if preset_fits(p, appliance.model)), named[0] if named else None)
    if preset is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_preset",
            translation_placeholders={"preset": wanted},
        )
    fahrenheit = hass.config.units.temperature_unit == UnitOfTemperature.FAHRENHEIT
    try:
        settings = applied_settings(preset, appliance.model, appliance.settings, fahrenheit=fahrenheit)
    except PresetError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="preset_does_not_fit",
            translation_placeholders={"preset": wanted, "error": str(err)},
        ) from err
    return settings, preset.spoken_name


def _oven_sent(
    hass: HomeAssistant, settings: CookSettings, asked: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """The oven cook as it was sent, and a sentence for each thing asked for that
    the mode does not allow and was sent as something else (`bov950_phase`)."""
    from .panel_spec import LEVELS

    phase = bov950_phase(settings)
    mode = OVEN_MODES[settings.mode]
    what = mode.option.replace("_", " ").capitalize()
    celsius = phase.get("temperatureCelsius")
    if celsius is not None and settings.temperature_c is not None \
            and abs(celsius - settings.temperature_c) <= 0.5:
        # Sent in whole °C: the same temperature, said as it was asked for.
        celsius = settings.temperature_c
    seconds = phase["seconds"]
    sent = {
        "mode": settings.mode,
        "temperature": _temperature(hass, celsius),
        "duration_minutes": _minutes(seconds),
    }
    level = next(
        (name for name, value in LEVELS.get(mode.type, {}).items() if value == phase.get("level")),
        None,
    )
    if level is not None:
        sent["level"] = level
    changed = []
    if asked.get(ATTR_TEMPERATURE) is not None:
        if celsius is None:
            changed.append(f"{what} cooks at a level, not a temperature, so the temperature was left out.")
        elif celsius != settings.temperature_c:
            low, high = temp_limits(MODEL_BOV950, settings)
            changed.append(
                f"{what} goes from {_degrees(hass, low)} to {_degrees(hass, high)}, "
                f"so it was set to {_degrees(hass, celsius)}."
            )
    if asked.get(ATTR_DURATION) is not None and seconds != settings.duration_s:
        limits = mode.min_seconds(phase.get("level")), mode.max_seconds(celsius, phase.get("level"))
        changed.append(
            f"{what} runs from {_span(limits[0])} to {_span(limits[1])} at this setting, "
            f"so it was set to {_span(seconds)}."
        )
    if asked.get(ATTR_CONVECTION) not in (None, phase["convection"]):
        changed.append(f"{what} always uses convection {phase['convection']}.")
    return sent, changed


async def _start(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    coordinator, appliance = find_appliance(hass, call.data.get(ATTR_APPLIANCE))
    coordinator.ensure_can_start(appliance)
    if appliance.status.active:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="already_cooking",
            translation_placeholders={"appliance": appliance_name(hass, appliance)},
        )
    options = dict(call.data)
    # Anything said beside a preset, or instead of one, besides naming the appliance.
    changed = any(key not in (ATTR_APPLIANCE, ATTR_PRESET) for key in options)
    if options.get(ATTR_PRESET):
        base, preset_name = await _preset_settings(hass, appliance, options[ATTR_PRESET])
        # The preset is the starting point; anything said beside it wins.
        # Keep the person's timer and keep-warm switches, as a mode change does.
        preset_appliance = replace(appliance, settings=base)
        settings = start_settings(hass, preset_appliance, options)
        source = f"the {preset_name} preset" + (", changed at the start" if changed else "")
    else:
        settings = start_settings(hass, appliance, options)
        source = None
        if changed:
            source = coordinator.settings_source(appliance) + ", changed at the start"
    # The last cook says where its settings came from once the appliance reports it.
    await coordinator.async_start_cook(appliance, settings, source)
    name = appliance_name(hass, appliance)
    unit = hass.config.units.temperature_unit
    answer: dict[str, Any] = {
        "appliance": name,
        "started": True,
        "temperature": _temperature(hass, settings.temperature_c),
        "temperature_unit": unit,
        "duration_minutes": _minutes(settings.duration_s) or None,
    }
    if appliance.model == MODEL_BOV950:
        sent, changed_to = _oven_sent(hass, settings, options)
        answer.update(sent)
        answer["message"] = " ".join([
            f"Sent the cook to {name}. The oven waits for Start to be pressed on its "
            "panel before it heats.",
            *changed_to,
        ])
    else:
        answer["message"] = f"Started {name}."
    return answer


async def _stop(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    coordinator, appliance = find_appliance(hass, call.data.get(ATTR_APPLIANCE))
    name = appliance_name(hass, appliance)
    status, report = appliance.status, coordinator.offline_report(appliance)
    cooking = status.cooking or status.cook_loaded
    if report is not None and not cooking:
        # The appliance is offline: nothing can be stopped, and "isn't cooking" is
        # not known. A refusal when a cook was open as contact went, because
        # somebody has to go and stop it.
        if coordinator.cook_open(appliance):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="cannot_stop_offline",
                translation_placeholders={"appliance": name, "reason": report["text"]},
            )
        message = f"Nothing was stopped. {report['text']}"
        if appliance.last_contact is not None:
            message += " No cook was running when it was last heard from."
        return {"appliance": name, "stopped": False, "message": message}
    # The live connection is down, or being opened again: the last report is not
    # about now, so an appliance last seen idle may be cooking.
    unseen = report is not None or coordinator.renewing
    if not cooking and not unseen:
        return {"appliance": name, "stopped": False, "message": f"{name} isn't cooking."}
    # Sent with the live connection down too: the request goes another way, and
    # may well arrive. Whether it did cannot be seen then, so that is said.
    await coordinator.async_stop_cook(appliance)
    message = f"Stopped {name}."
    if unseen:
        message = (
            f"Sent the stop to {name}, but whether it stopped cannot be seen: "
            "the live connection to it is down. "
        )
        if not cooking:
            message += "No cook was running when it was last heard from. "
        message += "Check the appliance."
    return {"appliance": name, "stopped": True, "message": message}


async def _continue(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    coordinator, appliance = find_appliance(hass, call.data.get(ATTR_APPLIANCE))
    name = appliance_name(hass, appliance)
    # Before its last report is read: whether it is waiting now is not known then.
    coordinator.ensure_seen(appliance)
    status = appliance.status
    if not (status.state in WAITING_STATES and status.active):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="nothing_to_continue",
            translation_placeholders={"appliance": name},
        )
    await coordinator.async_finish_wait(appliance)
    return {"appliance": name, "continued": True, "message": f"Pressed Continue on {name}."}


def async_register_services(hass: HomeAssistant) -> None:
    """Register the services brAIn calls. Every one answers."""
    table = (
        (SERVICE_GET_STATUS, _get_status, APPLIANCE_SCHEMA, SupportsResponse.ONLY),
        (SERVICE_GET_PRESETS, _get_presets, APPLIANCE_SCHEMA, SupportsResponse.ONLY),
        (SERVICE_START, _start, START_SCHEMA, SupportsResponse.OPTIONAL),
        (SERVICE_STOP, _stop, APPLIANCE_SCHEMA, SupportsResponse.OPTIONAL),
        (SERVICE_CONTINUE, _continue, APPLIANCE_SCHEMA, SupportsResponse.OPTIONAL),
    )
    for name, handler, schema, responds in table:

        async def run(call: ServiceCall, handler=handler) -> dict[str, Any]:
            return await handler(hass, call)

        hass.services.async_register(DOMAIN, name, run, schema=schema, supports_response=responds)
