"""brAIn's triggers for automations: `brain.stale` and `brain.recovered`.

Plain code, no Claude run. They answer the two questions Home Assistant's
own triggers make awkward:

- `stale`: something has gone quiet. Fires when an entity has not reported
  for a while, even if its state never changed — the temperature sensor
  whose battery died at 21.4 °C still says 21.4 °C.
- `recovered`: something came back. Fires when an entity returns from
  unavailable or unknown, optionally only after it had been gone a while.

These are Home Assistant's new-style integration triggers (`async_get_triggers`),
which the automation editor lists with their own fields. Home Assistant
imports this module only when an automation uses one of them, so a core
that does not have the API leaves the rest of brAIn untouched.

`did_not_trigger` is passed by Home Assistant 2026.10 and later and by no
older one, so it stays optional; these triggers have nothing to report to it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import voluptuous as vol

from homeassistant.const import CONF_OPTIONS, CONF_TARGET, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
)
from homeassistant.helpers.target import (
    TargetSelection,
    async_extract_referenced_entity_ids,
)
from homeassistant.helpers.trigger import Trigger, TriggerActionRunner, TriggerConfig
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

try:  # Same-state reports (2024.5+): a sensor repeating 21.4 is alive.
    from homeassistant.helpers.event import async_track_state_report_event
except ImportError:  # pragma: no cover — older core: changes only
    async_track_state_report_event = None  # type: ignore[assignment]

GONE = (STATE_UNAVAILABLE, STATE_UNKNOWN)

_STALE_SCHEMA = vol.Schema({
    vol.Required(CONF_TARGET): cv.TARGET_FIELDS,
    vol.Required(CONF_OPTIONS): {
        vol.Required("for"): vol.All(
            cv.positive_time_period, vol.Range(min=timedelta(seconds=1))),
        vol.Optional("include_unavailable", default=False): cv.boolean,
    },
})

_RECOVERED_SCHEMA = vol.Schema({
    vol.Required(CONF_TARGET): cv.TARGET_FIELDS,
    vol.Optional(CONF_OPTIONS, default={}): {
        vol.Optional("for", default=timedelta(0)): cv.positive_time_period,
    },
})


def _entities(hass: HomeAssistant, selection: TargetSelection) -> set[str]:
    found = async_extract_referenced_entity_ids(hass, selection, expand_group=False)
    return set(found.referenced) | set(found.indirectly_referenced)


@callback
def _follow(hass: HomeAssistant, selection: TargetSelection, entities: set[str],
            moved: Callable[[set[str], set[str]], None]) -> CALLBACK_TYPE:
    """Keep `entities` what the target names, and say what came and went: a
    sensor given the label or the area a month later is watched from then on.
    These are the three registries that decide it, as for Home Assistant's
    own target triggers."""
    @callback
    def _look(_event: Any) -> None:
        now = _entities(hass, selection)
        came, went = now - entities, entities - now
        if came or went:
            entities.difference_update(went)
            entities.update(came)
            moved(came, went)

    unsubs = [hass.bus.async_listen(event, _look) for event in (
        er.EVENT_ENTITY_REGISTRY_UPDATED, dr.EVENT_DEVICE_REGISTRY_UPDATED,
        ar.EVENT_AREA_REGISTRY_UPDATED)]

    @callback
    def _stop() -> None:
        for unsub in unsubs:
            unsub()

    return _stop


class StaleTrigger(Trigger):
    """An entity has not reported for `for`."""

    @classmethod
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        return _STALE_SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: TriggerConfig) -> None:
        super().__init__(hass, config)
        self._selection = TargetSelection(config.target or {})
        options = config.options or {}
        self._for: timedelta = options["for"]
        self._include_unavailable: bool = options.get("include_unavailable", False)

    async def async_attach_runner(self, run_action: TriggerActionRunner,
                                  did_not_trigger: Any = None) -> CALLBACK_TYPE:
        hass = self._hass
        entities = _entities(hass, self._selection)
        timers: dict[str, CALLBACK_TYPE] = {}

        @callback
        def _arm(entity_id: str, last: datetime) -> None:
            old = timers.pop(entity_id, None)
            if old:
                old()
            state = hass.states.get(entity_id)
            if state is not None and state.state in GONE and not self._include_unavailable:
                # Unavailable is its own problem with its own trigger; a
                # silence that starts there is not "gone quiet".
                return
            delay = (last + self._for - dt_util.utcnow()).total_seconds()

            @callback
            def _fire(_now: Any) -> None:
                timers.pop(entity_id, None)
                current = hass.states.get(entity_id)
                run_action(
                    {"entity_id": entity_id, "for": self._for, "last_reported": last,
                     "to_state": current},
                    f"{entity_id} has not reported for {self._for}",
                )

            timers[entity_id] = async_call_later(hass, max(delay, 0), _fire)

        @callback
        def _heard(event) -> None:
            entity_id = event.data.get("entity_id")
            if entity_id in entities:
                _arm(entity_id, dt_util.utcnow())

        unsubs: list[CALLBACK_TYPE] = []

        @callback
        def _watch(came: set[str], went: set[str]) -> None:
            for entity_id in went:
                timer = timers.pop(entity_id, None)
                if timer:
                    timer()
            for entity_id in came:
                state = hass.states.get(entity_id)
                last = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
                _arm(entity_id, last or dt_util.utcnow())
            for unsub in unsubs:
                unsub()
            unsubs[:] = [async_track_state_change_event(hass, list(entities), _heard)]
            if async_track_state_report_event is not None:
                unsubs.append(async_track_state_report_event(hass, list(entities), _heard))

        _watch(entities, set())
        unfollow = _follow(hass, self._selection, entities, _watch)

        @callback
        def _detach() -> None:
            unfollow()
            for unsub in unsubs:
                unsub()
            for timer in timers.values():
                timer()
            timers.clear()

        return _detach


class RecoveredTrigger(Trigger):
    """An entity came back from unavailable or unknown."""

    @classmethod
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        return _RECOVERED_SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: TriggerConfig) -> None:
        super().__init__(hass, config)
        self._selection = TargetSelection(config.target or {})
        self._for: timedelta = (config.options or {}).get("for", timedelta(0))

    async def async_attach_runner(self, run_action: TriggerActionRunner,
                                  did_not_trigger: Any = None) -> CALLBACK_TYPE:
        hass = self._hass
        entities = _entities(hass, self._selection)
        # Since when, per entity. Not the old state's own time: a device
        # often comes back through `unknown`, which is seconds old.
        gone_since: dict[str, datetime] = {}

        @callback
        def _changed(event) -> None:
            old = event.data.get("old_state")
            new = event.data.get("new_state")
            if new is None:
                gone_since.pop(event.data.get("entity_id"), None)
                return
            if new.state in GONE:
                gone_since.setdefault(new.entity_id, new.last_changed)
                return
            since = gone_since.pop(new.entity_id, None)
            if old is None or old.state not in GONE:
                return
            away = new.last_changed - (since or old.last_changed)
            if away < self._for:
                return
            run_action(
                {"entity_id": new.entity_id, "from_state": old, "to_state": new,
                 "away": away},
                f"{new.entity_id} came back after {away}",
                event.context,
            )

        unsub: CALLBACK_TYPE | None = None

        @callback
        def _watch(came: set[str], went: set[str]) -> None:
            nonlocal unsub
            for entity_id in went:
                gone_since.pop(entity_id, None)
            for state in map(hass.states.get, came):
                if state is not None and state.state in GONE:
                    gone_since[state.entity_id] = state.last_changed
            if unsub:
                unsub()
            unsub = async_track_state_change_event(hass, list(entities), _changed)

        _watch(entities, set())
        unfollow = _follow(hass, self._selection, entities, _watch)

        @callback
        def _detach() -> None:
            unfollow()
            if unsub:
                unsub()

        return _detach


TRIGGERS: dict[str, type[Trigger]] = {
    "stale": StaleTrigger,
    "recovered": RecoveredTrigger,
}


async def async_get_triggers(hass: HomeAssistant) -> dict[str, type[Trigger]]:
    """brAIn's triggers."""
    return TRIGGERS
