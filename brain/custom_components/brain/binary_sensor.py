"""System health binary sensor for brAIn.

Reports whether the add-on's assist channel is answering — the worker
pool's live /health (only while its loop goes round), the panel's own
verdict, the pool's heartbeat file aged by its mtime, or for a classic
listener the panel's roll-call (`assist_health.judge`). Never unavailable:
nothing to read is unknown with a reason.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import timedelta
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import assist_health
from .const import (
    DIAGNOSTICS_FILENAME,
    DOMAIN,
    POOL_STATUS_FILENAME,
    SHARED_DIR,
)
from .learning import read_open_hypotheses
from .status_mirror import STATUS_FILENAME
from .status_mirror import queue as status_queue

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=60)

# Heartbeat freshness lives in `assist_health` (held equal to the panel's).
HEARTBEAT_FRESH_S = assist_health.HEARTBEAT_FRESH_S


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the health sensor (account-wide, once)."""
    domain_data = hass.data.get(DOMAIN, {})
    if domain_data.get("_health_added"):
        return
    domain_data["_health_added"] = True
    domain_data["_health_entry"] = config_entry.entry_id

    bridge = domain_data.get(config_entry.entry_id)
    entities = [
        BruhClaudeHealthSensor(config_entry, bridge),
        BrainNeedsYouSensor(config_entry),
        BrainWantsInputSensor(config_entry),
    ]
    # BRUH Browser's "waiting on you", only where the add-on has run here.
    # A first install needs brAIn reloaded to add it.
    from .sensor import browser_token_path
    if await hass.async_add_executor_job(os.path.exists, browser_token_path(hass)):
        entities.append(BrowserWaitingSensor(config_entry))
    async_add_entities(entities, update_before_add=True)


class BruhClaudeHealthSensor(BinarySensorEntity):
    """On while voice is answering — the rule is `assist_health.judge`.

    The pool's live answer first (and only while its main loop is going
    round), then the panel's own verdict out of the diagnostics mirror, then
    the pool's heartbeat file aged by its mtime, then the roll-call for a
    classic-listener house. Never unavailable: nothing to read is unknown
    with a `reason`.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Assist healthy"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, "system_health")},
        name="brAIn System",
        manufacturer="BRUH Automation",
        model="brAIn add-on",
    )

    def __init__(self, config_entry: ConfigEntry, bridge) -> None:
        self._bridge = bridge
        self._attr_unique_id = f"{DOMAIN}_assist_healthy"
        self._attr_is_on = None
        self._attrs: dict[str, Any] = {
            "transport": None, "reason": "not read yet"}

    @property
    def available(self) -> bool:
        # HA hides an unavailable entity's attributes, and the reason is
        # the point: "unknown, because…" is a state, never an absence.
        return True

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def async_update(self) -> None:
        http = None
        if self._bridge is not None:
            try:
                http = await self._bridge.async_api_health()
            except Exception:  # noqa: BLE001 — a sensor must not take HA down
                http = None
        heartbeat, beat_age, mirror, mirror_age = \
            await self.hass.async_add_executor_job(self._read_files)
        try:
            on, attrs = assist_health.judge(
                http=http if isinstance(http, dict) else None,
                heartbeat=heartbeat, heartbeat_age_s=beat_age,
                mirror=mirror, mirror_age_h=mirror_age)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("could not judge assist health", exc_info=True)
            on, attrs = None, {"transport": None,
                               "reason": "brAIn could not read its own state"}
        self._attr_is_on = on
        self._attrs = attrs

    def _read_files(self):
        """The heartbeat and the diagnostics mirror, each with its file's age
        (mtime, never a stamp inside it)."""
        def read(name: str):
            path = self.hass.config.path(SHARED_DIR, name)
            try:
                stat = os.stat(path)
                with open(path) as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                return None, None
            if not isinstance(data, dict):
                return None, None
            return data, max(0.0, time.time() - stat.st_mtime)

        beat, beat_age = read(POOL_STATUS_FILENAME)
        mirror, mirror_age_s = read(DIAGNOSTICS_FILENAME)
        mirror_age = None if mirror_age_s is None else mirror_age_s / 3600.0
        return beat, beat_age, mirror, mirror_age


class BrainNeedsYouSensor(BinarySensorEntity):
    """`binary_sensor.brain_needs_you`: on while the queue is not empty.

    The queue is the panel's one list of decisions, counted in one place
    (`areas/status._queued`) and published in the status mirror, so this is
    on exactly when the Needs you badge shows a number. `by_kind` says how
    many of each kind (findings, questions, suggestions, updates and the
    rest) and adds up to `count`. It replaces
    the old "Waiting on you" sensor as the thing to automate "brAIn needs
    me" on: that one only ever counted the guesses, which is why it is
    now called what it counts ("Questions waiting").

    A mirror that is missing or stale reads as unknown with the reason —
    never "off", because "nothing needs you" is the one wrong answer that
    hides a problem.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Needs you"
    _attr_icon = "mdi:account-alert-outline"
    _attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, "system_health")},
        name="brAIn System",
        manufacturer="BRUH Automation",
        model="brAIn add-on",
    )

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_needs_you"
        # Asked for by name, for the reason `sensor.brain_status` is.
        self.entity_id = "binary_sensor.brain_needs_you"
        self._attr_is_on = None
        self._count: int | None = None
        self._by_kind: dict[str, int] = {}
        self._reason = "not read yet"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"count": self._count, "by_kind": self._by_kind}
        if self._reason:
            attrs["reason"] = self._reason
        return attrs

    def update(self) -> None:
        try:
            value, kinds, reason = status_queue(
                self.hass.config.path(SHARED_DIR, STATUS_FILENAME))
        except Exception:  # noqa: BLE001 — a sensor must not take HA down
            _LOGGER.debug("could not read the status mirror", exc_info=True)
            value, kinds, reason = None, {}, "the status file could not be read"
        self._count = value
        self._by_kind = kinds
        self._reason = reason
        self._attr_is_on = None if value is None else value > 0


class BrainWantsInputSensor(BinarySensorEntity):
    """On when brAIn has a guess waiting on a yes/no.

    This exists to be *automatable*. A guess sitting in a panel nobody has
    open is a guess that expires unanswered; a binary sensor can push it to
    a phone, where answering costs one tap.

    It was called "Waiting on you", which read as the whole queue while it
    counted only the guesses — `binary_sensor.brain_needs_you` is the
    queue now. The unique id is unchanged so its history, its entity id
    and every automation built on its `questions` attribute keep working.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Questions waiting"
    _attr_icon = "mdi:comment-question-outline"
    _attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, "brain_memory")},
        name="brAIn Memory",
        manufacturer="BRUH Automation",
        model="Home memory",
    )

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_wants_input"
        self._attr_is_on = False
        self._pending: list[dict] = []

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # The text is the point — an automation that only knows "something is
        # pending" can't put the actual question on a lock screen. The id is
        # the other half: it is what `brain.answer_question` takes, so a
        # notification's Yes/No can name the guess it was about rather than
        # matching its sentence back.
        return {
            "pending": [h["text"] for h in self._pending],
            "questions": [{"ts": h["ts"], "text": h["text"],
                           "topic": h.get("topic") or ""}
                          for h in self._pending],
            "count": len(self._pending),
            "oldest": self._pending[0]["text"] if self._pending else None,
            "oldest_ts": self._pending[0]["ts"] if self._pending else None,
        }

    def update(self) -> None:
        try:
            self._pending = read_open_hypotheses(self.hass)
        except Exception:  # noqa: BLE001 — a sensor must not take HA down
            _LOGGER.debug("could not read the hypothesis queue", exc_info=True)
            self._pending = []
        self._attr_is_on = bool(self._pending)


class BrowserWaitingSensor(BinarySensorEntity):
    """`binary_sensor.bruh_browser_waiting_on_you`: on while an errand waits
    on a person (a login, a question, a cart to look at). Unknown, with a
    reason, when the add-on cannot be asked; never off by guess."""

    _attr_has_entity_name = False
    _attr_should_poll = True
    _attr_name = "BRUH Browser waiting on you"
    _attr_icon = "mdi:account-clock-outline"

    def __init__(self, config_entry: ConfigEntry) -> None:
        from .sensor import BROWSER_DEVICE
        self._entry = config_entry
        self._attr_device_info = BROWSER_DEVICE
        self._attr_unique_id = f"{DOMAIN}_browser_waiting_on_you"
        self.entity_id = "binary_sensor.bruh_browser_waiting_on_you"
        self._attr_is_on = None
        self._attrs: dict[str, Any] = {"reason": "not read yet"}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def async_update(self) -> None:
        from .sensor import async_browser_snapshot
        state, attrs = await async_browser_snapshot(self.hass)
        waiting = attrs.get("waiting_on_you")
        self._attr_is_on = waiting if isinstance(waiting, bool) else None
        self._attrs = ({"reason": attrs["reason"]} if state == "unknown"
                       else {"errands_waiting_on_you":
                             attrs["errands_waiting_on_you"]})
