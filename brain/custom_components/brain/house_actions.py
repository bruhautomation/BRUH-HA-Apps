"""brAIn's house actions: native `brain.*` actions for automations and scripts.

Everything here is plain code. No Claude run, no usage and no sign-in:
these are the actions a person picks in the automation editor, and Claude
reaches the same ones through `call_service` when asked.

- Holds:    `turn_on_for` / `turn_off_for` put something in a state for a
            while and put it back afterwards. An automation turned off for
            a while is a snooze. Holds survive a restart, and a hold whose
            entity somebody changed by hand is dropped, never fought.
            `list_holds` and `cancel_hold` see and end them.
- Steps:    `step` moves a number by an amount or by the entity's own step
            (brightness, colour temperature, a thermostat's target, a
            cover's position, volume, a fan's speed, a number helper),
            clamped to what the entity says it can do.
- Cycling:  `cycle` moves to the next or previous mode, preset, effect,
            source or option.
- Repairs:  `list_repairs` reads Settings › System › Repairs, and
            `ignore_repairs` ignores or un-ignores issues in bulk.
- Updates:  `install_updates` installs every waiting update, previewed by
            default, with Home Assistant itself left out unless asked.
- Polling:  `set_polling` turns an integration's polling off or on.

They are registered as Power Tools (`power_tools.POWER_TOOLS`), so they share
the admin gate, the audit log and the voice refusal with every other
`brain.*` administration service.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError

try:
    from homeassistant.exceptions import ServiceValidationError
except ImportError:  # pre-2023.12
    ServiceValidationError = HomeAssistantError  # type: ignore[assignment,misc]

from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Holds: turn on for / turn off for
# ---------------------------------------------------------------------------

HOLD_STORE_KEY = f"{DOMAIN}.holds"
HOLD_STORE_VERSION = 1
HOLDS_KEY = "_house_action_holds"

# Domains with a turn_on and a turn_off that mean "on" and "off". Locks,
# covers, alarm panels and valves are left out on purpose: "unlock the door
# for an hour" is a decision for a person, not a timer, and the action
# gate's rules for those live in the panel.
HOLD_DOMAINS = frozenset({
    "automation", "climate", "fan", "humidifier", "input_boolean", "light",
    "media_player", "remote", "siren", "switch",
})

# States that read as "off" for the domains above. A media player on
# standby is off; one that is idle, paused or playing is on.
_OFF_STATES = frozenset({"off", "standby"})
_NO_STATE = frozenset({"unavailable", "unknown"})

MAX_HOLD = timedelta(days=31)

# When the time is up and the thing cannot be put back at that moment. One
# that is offline is put back when it returns, for this long: a restart or an
# outage is over by then, and a bulb switched back on at the wall the next
# evening is somebody wanting light. One that did not take the command is
# asked again.
OFFLINE_WAIT = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=1)
RETRIES = 5


def _is_on(state: str) -> bool:
    return state not in _OFF_STATES


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Holds:
    """Every running hold, kept in `.storage` so a restart does not lose
    the promise to put something back."""

    def __init__(self, hass: HomeAssistant) -> None:
        # Imported here, not at module load: only a hold needs them.
        from homeassistant.helpers.storage import Store

        self.hass = hass
        self.store = Store(hass, HOLD_STORE_VERSION, HOLD_STORE_KEY)
        self.holds: dict[str, dict[str, Any]] = {}
        self._timers: dict[str, Any] = {}
        self._watch = None
        self._loaded = False
        self._since = _utcnow()

    async def async_load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        data = await self.store.async_load() or {}
        holds = data.get("holds") if isinstance(data, dict) else None
        for entity_id, hold in (holds or {}).items():
            if isinstance(hold, dict) and hold.get("until") and hold.get("set") in ("on", "off"):
                self.holds[entity_id] = hold
        for entity_id in list(self.holds):
            self._schedule(entity_id, after_restart=True)
        self._rewatch()

    @callback
    def _save(self) -> None:
        self.store.async_delay_save(lambda: {"holds": self.holds}, 1)

    @callback
    def _schedule(self, entity_id: str, after_restart: bool = False,
                  at: datetime | None = None) -> None:
        old = self._timers.pop(entity_id, None)
        if old:
            old()
        hold = self.holds.get(entity_id)
        if hold is None:
            return
        until = self._until(hold)
        if until is None:
            self.holds.pop(entity_id, None)
            self._save()
            return
        if at is not None:
            until = at
        if after_restart:
            # A hold that ran out while Home Assistant was down ends a few
            # seconds after start, once the entity has had a chance to load.
            until = max(until, _utcnow() + timedelta(seconds=5))

        from homeassistant.helpers.event import async_track_point_in_utc_time

        @callback
        def _due(_now) -> None:
            self._timers.pop(entity_id, None)
            self.hass.async_create_task(self._async_end(entity_id, timed=True))

        self._timers[entity_id] = async_track_point_in_utc_time(self.hass, _due, until)

    @staticmethod
    def _until(hold: dict[str, Any]) -> datetime | None:
        try:
            until = datetime.fromisoformat(hold["until"])
        except (KeyError, TypeError, ValueError):
            return None
        return until if until.tzinfo else until.replace(tzinfo=timezone.utc)

    @callback
    def _rewatch(self) -> None:
        """Listen to the held entities, so a change by hand ends the hold.

        A change by hand is one away from the held side, so it can only
        follow the entity having reported that side (`seen`): a television
        told to turn off goes on saying "playing", and clears its title,
        for as long as it takes to shut down. And an entity that comes back
        after its time was up is put back then."""
        if self._watch:
            self._watch()
            self._watch = None
        if not self.holds:
            return
        from homeassistant.helpers.event import async_track_state_change_event

        @callback
        def _changed(event) -> None:
            entity_id = event.data.get("entity_id")
            hold = self.holds.get(entity_id)
            new = event.data.get("new_state")
            if hold is None or new is None or new.state in _NO_STATE:
                return
            old = event.data.get("old_state")
            until = self._until(hold)
            if (old is None or old.state in _NO_STATE) and until and until <= _utcnow():
                self.hass.async_create_task(self._async_end(entity_id, timed=True))
            elif _is_on(new.state) == (hold["set"] == "on"):
                if not hold.get("seen", True):
                    hold["seen"] = True
                    self._save()
            elif hold.get("seen", True):
                _LOGGER.info("brAIn hold on %s ended: it was changed by hand", entity_id)
                self._drop(entity_id)

        self._watch = async_track_state_change_event(self.hass, list(self.holds), _changed)

    @callback
    def _drop(self, entity_id: str) -> None:
        timer = self._timers.pop(entity_id, None)
        if timer:
            timer()
        if self.holds.pop(entity_id, None) is not None:
            self._save()
            self._rewatch()

    async def _async_switch(self, entity_id: str, on: bool,
                            by_person: bool = True) -> None:
        domain = entity_id.split(".", 1)[0]
        data: dict[str, Any] = {"entity_id": entity_id}
        if domain == "automation" and not on and not by_person:
            # Left out, turn_off stops the automation's running actions, and
            # an automation that snoozes itself is one of them: it would end
            # here, before its hold was written, and stay off for good. An
            # automation's run never carries a user; for a person's call the
            # actions stop, which is what somebody snoozing a siren wants.
            data["stop_actions"] = False
        await self.hass.services.async_call(
            domain, "turn_on" if on else "turn_off", data, blocking=True,
        )

    async def _async_end(self, entity_id: str, restore: bool = True,
                         timed: bool = False) -> str:
        """End a hold. `timed` is the hold running out: nobody is waiting on
        the answer, so what cannot be put back now is kept and tried again."""
        hold = self.holds.get(entity_id)
        if hold is None:
            return "not_held"
        state = self.hass.states.get(entity_id)
        if timed and (state is None or state.state in _NO_STATE):
            # From this start of Home Assistant at the earliest: a hold that
            # ran out while it was off for a night still waits for the mesh.
            give_up = max(self._until(hold) or _utcnow(), self._since) + OFFLINE_WAIT
            if _utcnow() < give_up:
                # `_changed` ends it when the entity is back; this timer is
                # for one that never is.
                self._schedule(entity_id, at=give_up)
                return "waiting"
        self._drop(entity_id)
        if not restore:
            return "dropped"
        if state is None or state.state in _NO_STATE:
            _LOGGER.info("brAIn hold on %s ended with nothing to put back: it is %s",
                         entity_id, state.state if state else "gone")
            return "unavailable"
        if _is_on(state.state) != (hold["set"] == "on"):
            return "changed_by_hand"
        try:
            await self._async_switch(entity_id, hold["set"] != "on")
        except Exception as err:  # noqa: BLE001 — an integration raises whatever its library does
            tries = hold.get("tries", 0) + 1
            if timed and tries < RETRIES and entity_id not in self.holds:
                self.holds[entity_id] = {**hold, "tries": tries}
                self._save()
                self._schedule(entity_id, at=_utcnow() + RETRY_AFTER)
                self._rewatch()
                return "retrying"
            _LOGGER.warning("brAIn could not put %s back: %s", entity_id, err)
            return "failed"
        return "put_back"

    async def async_start(self, entity_id: str, on: bool, duration: timedelta,
                          by_person: bool = True) -> dict:
        state = self.hass.states.get(entity_id)
        if state is None:
            raise ServiceValidationError(f"{entity_id} does not exist.")
        if state.state in _NO_STATE:
            return {"entity_id": entity_id, "result": "skipped",
                    "reason": f"it is {state.state}"}
        held = self.holds.get(entity_id)
        want = "on" if on else "off"
        if held is not None and held["set"] != want:
            # The opposite hold is running: end it without putting it back,
            # and this one starts from here.
            self._drop(entity_id)
            held = None
        if held is None and _is_on(state.state) == on:
            # Already where the caller wants it, and not because of a hold.
            # Holding it would switch it the other way later, which is
            # changing something nobody asked to change.
            return {"entity_id": entity_id, "result": "skipped",
                    "reason": f"it is already {want}, so there is nothing to put back"}
        until = _utcnow() + duration
        if held is None:
            await self._async_switch(entity_id, on, by_person)
            state = self.hass.states.get(entity_id) or state
        seen = _is_on(state.state) == on and state.state not in _NO_STATE
        self.holds[entity_id] = {"set": want, "until": until.isoformat(), "seen": seen,
                                 "started": (held or {}).get("started") or _utcnow().isoformat()}
        self._save()
        self._schedule(entity_id)
        self._rewatch()
        return {"entity_id": entity_id, "result": "extended" if held else "held",
                "until": until.isoformat()}

    @callback
    def async_unload(self) -> None:
        for timer in self._timers.values():
            timer()
        self._timers.clear()
        if self._watch:
            self._watch()
            self._watch = None


async def async_holds(hass: HomeAssistant) -> Holds:
    data = hass.data.setdefault(DOMAIN, {})
    holds = data.get(HOLDS_KEY)
    if holds is None:
        holds = data[HOLDS_KEY] = Holds(hass)
    await holds.async_load()
    return holds


def _entities(call: ServiceCall) -> list[str]:
    raw = call.data.get("entity_id") or []
    if isinstance(raw, str):
        raw = [raw]
    found = list(dict.fromkeys(e for e in raw if isinstance(e, str) and e))
    if not found:
        raise ServiceValidationError("Name at least one entity in entity_id.")
    return found


def _duration(call: ServiceCall) -> timedelta:
    duration = call.data.get("duration")
    if not isinstance(duration, timedelta):
        raise ServiceValidationError("duration is required, like 01:00:00 for an hour.")
    if duration <= timedelta(0):
        raise ServiceValidationError(
            "A duration of zero would switch it and straight back; give a time "
            "longer than that.")
    if duration > MAX_HOLD:
        raise ServiceValidationError(
            "A hold can last at most 31 days. For longer, turn it off and leave a "
            "reminder on To Do.")
    return duration


async def _hold(hass: HomeAssistant, call: ServiceCall, on: bool) -> dict:
    entities = _entities(call)
    wrong = [e for e in entities if e.split(".", 1)[0] not in HOLD_DOMAINS]
    if wrong:
        raise ServiceValidationError(
            f"{', '.join(wrong)} cannot be held on or off. These actions work on "
            f"{', '.join(sorted(HOLD_DOMAINS))}; locks, covers, valves and alarm "
            "panels are left to a person on purpose.")
    duration = _duration(call)
    holds = await async_holds(hass)
    by_person = call.context.user_id is not None
    results = [await holds.async_start(e, on, duration, by_person) for e in entities]
    return {"results": results}


async def turn_on_for(hass: HomeAssistant, call: ServiceCall) -> dict:
    """Turn on for a while, then turn back off."""
    return await _hold(hass, call, True)


async def turn_off_for(hass: HomeAssistant, call: ServiceCall) -> dict:
    """Turn off for a while, then turn back on. For an automation: snooze."""
    return await _hold(hass, call, False)


async def list_holds(hass: HomeAssistant, call: ServiceCall) -> dict:
    holds = await async_holds(hass)
    return {"holds": [
        {"entity_id": entity_id, "held": hold["set"], "until": hold["until"],
         "started": hold.get("started")}
        for entity_id, hold in sorted(holds.holds.items(), key=lambda kv: kv[1]["until"])
    ]}


async def cancel_hold(hass: HomeAssistant, call: ServiceCall) -> dict:
    holds = await async_holds(hass)
    restore = call.data.get("restore", True)
    raw = call.data.get("entity_id")
    entities = _entities(call) if raw else list(holds.holds)
    return {"results": [
        {"entity_id": e, "result": await holds._async_end(e, restore=restore)}
        for e in entities
    ]}


# ---------------------------------------------------------------------------
# Step: move a number by an amount
# ---------------------------------------------------------------------------

# domain -> attribute -> how to read, bound and write it. `read` is a state
# attribute (or "state"), `step` the attribute naming the entity's own step
# (or a number), `lo`/`hi` attributes or numbers, then the service and the
# data key it takes.
STEPS: dict[str, dict[str, dict[str, Any]]] = {
    "light": {
        "brightness": {"read": "brightness", "scale": 100 / 255, "step": 10,
                       "lo": 1, "hi": 100, "service": "turn_on",
                       "key": "brightness_pct", "needs_on": True, "integer": True},
        "color_temp_kelvin": {"read": "color_temp_kelvin", "step": 250,
                              "lo": "min_color_temp_kelvin", "hi": "max_color_temp_kelvin",
                              "service": "turn_on", "key": "color_temp_kelvin",
                              "needs_on": True, "integer": True},
    },
    "climate": {
        # A thermostat that names no step of its own takes the one its card in
        # Home Assistant does: whole degrees in Fahrenheit, where half of one
        # is rounded back to where it was.
        "temperature": {"read": "temperature", "step": "target_temp_step",
                        "default_step": 0.5, "default_step_f": 1, "lo": "min_temp", "hi": "max_temp",
                        "service": "set_temperature", "key": "temperature"},
        "humidity": {"read": "humidity", "step": 5, "lo": "min_humidity",
                     "hi": "max_humidity", "service": "set_humidity", "key": "humidity",
                     "integer": True},
    },
    "water_heater": {
        "temperature": {"read": "temperature", "step": "target_temp_step",
                        "default_step": 1, "lo": "min_temp", "hi": "max_temp",
                        "service": "set_temperature", "key": "temperature"},
    },
    "humidifier": {
        "humidity": {"read": "humidity", "step": 5, "lo": "min_humidity",
                     "hi": "max_humidity", "service": "set_humidity", "key": "humidity",
                     "integer": True},
    },
    "cover": {
        "position": {"read": "current_position", "step": 10, "lo": 0, "hi": 100,
                     "service": "set_cover_position", "key": "position", "integer": True},
        "tilt_position": {"read": "current_tilt_position", "step": 10, "lo": 0, "hi": 100,
                          "service": "set_cover_tilt_position", "key": "tilt_position",
                          "integer": True},
    },
    "valve": {
        "position": {"read": "current_position", "step": 10, "lo": 0, "hi": 100,
                     "service": "set_valve_position", "key": "position", "integer": True},
    },
    "fan": {
        "percentage": {"read": "percentage", "step": "percentage_step", "default_step": 10,
                       "lo": 0, "hi": 100, "service": "set_percentage", "key": "percentage",
                       "needs_on": True, "integer": True, "speeds": True},
    },
    "media_player": {
        "volume": {"read": "volume_level", "scale": 100, "step": 5, "lo": 0, "hi": 100,
                   "service": "volume_set", "key": "volume_level", "write_scale": 0.01},
    },
    "number": {
        "value": {"read": "state", "step": "step", "default_step": 1, "lo": "min",
                  "hi": "max", "service": "set_value", "key": "value"},
    },
    "input_number": {
        "value": {"read": "state", "step": "step", "default_step": 1, "lo": "min",
                  "hi": "max", "service": "set_value", "key": "value"},
    },
}


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # NaN is not a number here


def _bound(attrs: dict, spec_value, fallback: float | None) -> float | None:
    if isinstance(spec_value, (int, float)):
        return float(spec_value)
    if isinstance(spec_value, str):
        found = _num(attrs.get(spec_value))
        return found if found is not None else fallback
    return fallback


async def step(hass: HomeAssistant, call: ServiceCall) -> dict:
    """Move a number up or down, clamped to what the entity can do."""
    direction = call.data.get("direction", "up")
    sign = -1 if direction == "down" else 1
    asked_attr = call.data.get("attribute")
    amount = call.data.get("amount")
    results = []
    for entity_id in _entities(call):
        domain = entity_id.split(".", 1)[0]
        table = STEPS.get(domain)
        if table is None:
            raise ServiceValidationError(
                f"{entity_id} has nothing brAIn can step. It steps "
                f"{', '.join(sorted(STEPS))}.")
        attr = asked_attr or next(iter(table))
        spec = table.get(attr)
        if spec is None:
            raise ServiceValidationError(
                f"A {domain} can be stepped by {', '.join(table)}, not {attr}.")
        state = hass.states.get(entity_id)
        if state is None:
            raise ServiceValidationError(f"{entity_id} does not exist.")
        if state.state in _NO_STATE:
            results.append({"entity_id": entity_id, "result": "skipped",
                            "reason": f"it is {state.state}"})
            continue
        if spec.get("needs_on") and not _is_on(state.state):
            results.append({"entity_id": entity_id, "result": "skipped",
                            "reason": "it is off, and stepping it would turn it on"})
            continue
        attrs = dict(state.attributes)
        raw = state.state if spec["read"] == "state" else attrs.get(spec["read"])
        current = _num(raw)
        if current is None:
            results.append({"entity_id": entity_id, "result": "skipped",
                            "reason": f"it reports no {attr} to step from"})
            continue
        current *= spec.get("scale", 1)
        size = _num(amount)
        if size is None:
            default = spec.get("default_step")
            if hass.config.units.temperature_unit == UnitOfTemperature.FAHRENHEIT:
                default = spec.get("default_step_f", default)
            size = _bound(attrs, spec["step"], default)
        if not size or size <= 0:
            raise ServiceValidationError("amount must be more than zero.")
        lo = _bound(attrs, spec["lo"], None)
        hi = _bound(attrs, spec["hi"], None)
        target = current + sign * size
        if spec.get("speeds") and amount is None and size <= 100:
            # One speed, not one share of a hundred: Home Assistant reports
            # speed k of n as the whole part of 100k/n and reads a percentage
            # as the speed at or above it, so 67 is still a three-speed fan's
            # top speed and 66 is its middle one.
            speeds = round(100 / size)
            speed = math.ceil(current * speeds / 100 - 1e-9) + sign
            target = max(0, min(speeds, speed)) * 100 // speeds
        if lo is not None:
            target = max(lo, target)
        if hi is not None:
            target = min(hi, target)
        if spec.get("integer"):
            target = int(round(target))
        else:
            target = round(target, 3)
        if target == round(current, 3):
            results.append({"entity_id": entity_id, "result": "at_limit",
                            "value": target})
            continue
        written = target * spec.get("write_scale", 1)
        await hass.services.async_call(
            domain, spec["service"], {"entity_id": entity_id, spec["key"]: written},
            blocking=True)
        results.append({"entity_id": entity_id, "result": "stepped", "attribute": attr,
                        "from": round(current, 3), "to": target})
    return {"results": results}


# ---------------------------------------------------------------------------
# Cycle: next or previous mode
# ---------------------------------------------------------------------------

# domain -> attribute -> (current, options attribute, service, data key).
# "state" as current means the entity's state is the mode.
CYCLES: dict[str, dict[str, tuple[str, str, str, str]]] = {
    "climate": {
        "hvac_mode": ("state", "hvac_modes", "set_hvac_mode", "hvac_mode"),
        "preset_mode": ("preset_mode", "preset_modes", "set_preset_mode", "preset_mode"),
        "fan_mode": ("fan_mode", "fan_modes", "set_fan_mode", "fan_mode"),
        "swing_mode": ("swing_mode", "swing_modes", "set_swing_mode", "swing_mode"),
        "swing_horizontal_mode": ("swing_horizontal_mode", "swing_horizontal_modes",
                                  "set_swing_horizontal_mode", "swing_horizontal_mode"),
    },
    "fan": {
        "preset_mode": ("preset_mode", "preset_modes", "set_preset_mode", "preset_mode"),
    },
    "humidifier": {
        "mode": ("mode", "available_modes", "set_mode", "mode"),
    },
    "water_heater": {
        "operation_mode": ("operation_mode", "operation_list", "set_operation_mode",
                           "operation_mode"),
    },
    "vacuum": {
        "fan_speed": ("fan_speed", "fan_speed_list", "set_fan_speed", "fan_speed"),
    },
    "light": {
        "effect": ("effect", "effect_list", "turn_on", "effect"),
    },
    "media_player": {
        "source": ("source", "source_list", "select_source", "source"),
        "sound_mode": ("sound_mode", "sound_mode_list", "select_sound_mode", "sound_mode"),
    },
    "remote": {
        "activity": ("current_activity", "activity_list", "turn_on", "activity"),
    },
    "select": {
        "option": ("state", "options", "select_option", "option"),
    },
    "input_select": {
        "option": ("state", "options", "select_option", "option"),
    },
}


async def cycle(hass: HomeAssistant, call: ServiceCall) -> dict:
    """Move to the next or previous mode, preset, effect, source or option."""
    backwards = call.data.get("direction", "next") == "previous"
    wrap = call.data.get("wrap", True)
    only = [str(o) for o in (call.data.get("options") or [])]
    asked_attr = call.data.get("attribute")
    results = []
    for entity_id in _entities(call):
        domain = entity_id.split(".", 1)[0]
        table = CYCLES.get(domain)
        if table is None:
            raise ServiceValidationError(
                f"{entity_id} has nothing brAIn can cycle. It cycles "
                f"{', '.join(sorted(CYCLES))}.")
        attr = asked_attr or next(iter(table))
        if attr not in table:
            raise ServiceValidationError(
                f"A {domain} can be cycled by {', '.join(table)}, not {attr}.")
        current_key, options_key, service, data_key = table[attr]
        state = hass.states.get(entity_id)
        if state is None:
            raise ServiceValidationError(f"{entity_id} does not exist.")
        if state.state in _NO_STATE:
            results.append({"entity_id": entity_id, "result": "skipped",
                            "reason": f"it is {state.state}"})
            continue
        offered = [str(o) for o in (state.attributes.get(options_key) or [])]
        choices = [o for o in offered if o in only] if only else offered
        if not choices:
            results.append({"entity_id": entity_id, "result": "skipped",
                            "reason": f"it offers no {attr} to choose from"})
            continue
        current = state.state if current_key == "state" else state.attributes.get(current_key)
        current = str(current) if current is not None else None
        if current in choices:
            index = choices.index(current) + (-1 if backwards else 1)
        else:
            index = len(choices) - 1 if backwards else 0
        if index < 0 or index >= len(choices):
            if not wrap:
                results.append({"entity_id": entity_id, "result": "at_end", "value": current})
                continue
            index %= len(choices)
        chosen = choices[index]
        if chosen == current:
            results.append({"entity_id": entity_id, "result": "only_one", "value": current})
            continue
        await hass.services.async_call(
            domain, service, {"entity_id": entity_id, data_key: chosen}, blocking=True)
        results.append({"entity_id": entity_id, "result": "changed", "attribute": attr,
                        "from": current, "to": chosen})
    return {"results": results}


# ---------------------------------------------------------------------------
# Repairs
# ---------------------------------------------------------------------------

def _issue_row(issue) -> dict:
    created = getattr(issue, "created", None)
    return {
        "domain": issue.domain,
        "issue_id": issue.issue_id,
        "translation_key": getattr(issue, "translation_key", None),
        "severity": str(getattr(getattr(issue, "severity", None), "value",
                                getattr(issue, "severity", "")) or "") or None,
        "is_fixable": bool(getattr(issue, "is_fixable", False)),
        "ignored": getattr(issue, "dismissed_version", None) is not None,
        "created": created.isoformat() if hasattr(created, "isoformat") else None,
        "learn_more_url": getattr(issue, "learn_more_url", None),
    }


def _active_issues(hass: HomeAssistant):
    registry = ir.async_get(hass)
    return [issue for issue in registry.issues.values() if getattr(issue, "active", True)]


async def list_repairs(hass: HomeAssistant, call: ServiceCall) -> dict:
    domain = call.data.get("domain")
    include_ignored = call.data.get("include_ignored", False)
    rows = [_issue_row(i) for i in _active_issues(hass)
            if (not domain or i.domain == domain)]
    if not include_ignored:
        rows = [r for r in rows if not r["ignored"]]
    rows.sort(key=lambda r: (r["domain"], r["issue_id"]))
    return {"count": len(rows), "repairs": rows}


async def ignore_repairs(hass: HomeAssistant, call: ServiceCall) -> dict:
    ignore = call.data.get("ignore", True)
    domain = call.data.get("domain")
    asked = [str(i) for i in (call.data.get("issue_id") or [])]
    if not domain and not asked:
        raise ServiceValidationError(
            "Name the repairs: an integration in domain, issue ids in issue_id, or both.")
    changed = []
    for issue in _active_issues(hass):
        if domain and issue.domain != domain:
            continue
        if asked and issue.issue_id not in asked and f"{issue.domain}.{issue.issue_id}" not in asked:
            continue
        is_ignored = getattr(issue, "dismissed_version", None) is not None
        if is_ignored == ignore:
            continue
        ir.async_ignore_issue(hass, issue.domain, issue.issue_id, ignore)
        changed.append({"domain": issue.domain, "issue_id": issue.issue_id})
    return {"ignored" if ignore else "unignored": changed, "count": len(changed)}


# ---------------------------------------------------------------------------
# Updates
# ---------------------------------------------------------------------------

# Installing one of these restarts Home Assistant or the machine under it,
# which would cut the rest of the list short. They go last, and only when
# asked for by name or with include_system.
SYSTEM_UPDATES = ("home_assistant_core_update", "home_assistant_supervisor_update",
                  "home_assistant_operating_system_update")
UPDATE_FEATURE_INSTALL = 1
UPDATE_FEATURE_BACKUP = 8


def _is_system(entity_id: str) -> bool:
    return entity_id.split(".", 1)[-1] in SYSTEM_UPDATES


async def install_updates(hass: HomeAssistant, call: ServiceCall) -> dict:
    dry_run = call.data.get("dry_run", True)
    backup = call.data.get("backup", False)
    include_system = call.data.get("include_system", False)
    named = call.data.get("entity_id")
    if isinstance(named, str):
        named = [named]
    candidates = []
    skipped = []
    for state in hass.states.async_all("update"):
        if named and state.entity_id not in named:
            continue
        if state.state != "on":
            continue
        if state.attributes.get("in_progress") not in (None, False):
            skipped.append({"entity_id": state.entity_id, "reason": "already installing"})
            continue
        if not int(state.attributes.get("supported_features") or 0) & UPDATE_FEATURE_INSTALL:
            skipped.append({"entity_id": state.entity_id,
                            "reason": "a notice only: cannot be installed from Home Assistant"})
            continue
        if _is_system(state.entity_id) and not include_system and not named:
            skipped.append({"entity_id": state.entity_id,
                            "reason": "restarts Home Assistant; add include_system"})
            continue
        candidates.append(state)
    candidates.sort(key=lambda s: _is_system(s.entity_id))
    plan = [{"entity_id": s.entity_id, "title": s.attributes.get("title"),
             "from": s.attributes.get("installed_version"),
             "to": s.attributes.get("latest_version")} for s in candidates]
    if dry_run:
        return {"dry_run": True, "would_install": plan, "skipped": skipped}
    installed, failed = [], []
    for state, row in zip(candidates, plan):
        data: dict[str, Any] = {"entity_id": state.entity_id}
        features = int(state.attributes.get("supported_features") or 0)
        if backup and features & UPDATE_FEATURE_BACKUP:
            data["backup"] = True
        system = _is_system(state.entity_id)
        try:
            # A system update restarts the thing answering this call, so
            # it is started and not waited for.
            await hass.services.async_call("update", "install", data, blocking=not system)
        except HomeAssistantError as err:
            failed.append({**row, "error": str(err)})
            continue
        installed.append({**row, "started_only": system})
    return {"dry_run": False, "installed": installed, "failed": failed, "skipped": skipped}


# ---------------------------------------------------------------------------
# Polling
# ---------------------------------------------------------------------------

async def set_polling(hass: HomeAssistant, call: ServiceCall) -> dict:
    polling = call.data["polling"]
    entry_id = call.data.get("config_entry_id")
    domain = call.data.get("domain")
    if not entry_id and not domain:
        raise ServiceValidationError("Name the integration in config_entry_id or domain.")
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None:
            raise ServiceValidationError(f"No integration entry {entry_id}.")
        entries = [entry]
    else:
        entries = hass.config_entries.async_entries(domain)
        if not entries:
            raise ServiceValidationError(f"No integration entries for {domain}.")
    changed = []
    for entry in entries:
        if entry.pref_disable_polling == (not polling):
            continue
        hass.config_entries.async_update_entry(entry, pref_disable_polling=not polling)
        if entry.state.recoverable:
            hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
        changed.append({"config_entry_id": entry.entry_id, "title": entry.title})
    return {"polling": polling, "changed": changed}
