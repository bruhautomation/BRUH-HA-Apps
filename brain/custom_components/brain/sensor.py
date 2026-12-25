"""Anthropic usage limit sensors for brAIn.

Reads real Anthropic account usage limits from usage-limits-tracker.py,
then exposes them as Home Assistant sensors.

These sensors are account-level — one set total, not per conversation agent.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import (
    CONF_INSIGHT_TEMPLATE,
    DIAGNOSTICS_FILENAME,
    DOMAIN,
    ENTRY_TYPE_INSIGHT,
    SHARED_DIR,
    SIGNAL_INSIGHT_UPDATE,
)
from .house_state import SITUATION_FILENAME
from .house_state import read as read_house_state
from . import browser_status, status_mirror
from .insight_format import build_card_yaml, make_preview

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=30)

USAGE_LIMITS_FILENAME = "usage_limits.json"

# A reading the tracker stopped refreshing is not a reading. It asks after
# every Claude run brAIn makes and on a half-hourly heartbeat besides — the
# figure only moves when a run spends something — so anything this old
# means it is failing or not running, and
# reporting last night's utilization as if it were now is the one answer
# worse than "unavailable". Same window the panel's usage_store applies to
# the same file. The tracker's 429 backoff waits are deliberately longer
# than this window, so during a rate-limit wall these sensors WILL go
# unavailable — the diagnostic sensor below reads the tracker's recorded
# ``last_error`` so that moment arrives with its reason attached.
USAGE_STALE_AFTER = timedelta(hours=2)

# Device that groups Anthropic usage limit sensors together.
USAGE_DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, "usage_limits")},
    name="brAIn Usage Limits",
    manufacturer="BRUH Automation",
    model="Anthropic usage limits",
)

# The device the add-on's own state hangs off: the to-do list, the house
# checks button, Assist's pool, the AI Task entity — and the health verdict,
# which is about all of those and nothing to do with usage limits.
SYSTEM_DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, "system_health")},
    name="brAIn System",
    manufacturer="BRUH Automation",
    model="brAIn add-on",
)


# ---------------------------------------------------------------------------
# Sensor descriptions — Anthropic usage limits (real account data)
# ---------------------------------------------------------------------------

# (key, name, icon, unit, state_class, device_class, period_key, value_key)
USAGE_LIMIT_TYPES: list[
    tuple[str, str, str, str | None, SensorStateClass | None, SensorDeviceClass | None, str, str]
] = [
    ("session_usage_percent", "Session Usage", "mdi:gauge", "%", None, None, "five_hour", "utilization"),
    ("session_usage_reset", "Session Usage Resets At", "mdi:timer-sand", None, None, SensorDeviceClass.TIMESTAMP, "five_hour", "resets_at"),
    ("weekly_usage_percent", "Weekly Usage", "mdi:gauge", "%", None, None, "seven_day", "utilization"),
    ("weekly_usage_reset", "Weekly Usage Resets At", "mdi:calendar-clock", None, None, SensorDeviceClass.TIMESTAMP, "seven_day", "resets_at"),
]


# ---------------------------------------------------------------------------
# Platform setup
# ---------------------------------------------------------------------------

async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up brAIn sensors (once, not per conversation)."""
    from . import entry_type, load_insight_payload  # local import: avoid cycle

    if entry_type(config_entry) == ENTRY_TYPE_INSIGHT:
        async_add_entities([
            BruhClaudeInsightSensor(hass, config_entry, load_insight_payload)
        ])
        return

    domain_data = hass.data.get(DOMAIN, {})

    # Guard: sensors are account-wide — only create them from the first entry.
    if domain_data.get("_sensors_added"):
        return
    domain_data["_sensors_added"] = True
    domain_data["_sensors_entry"] = config_entry.entry_id

    entities: list[SensorEntity] = []

    # Anthropic usage limit sensors (real account data from API)
    usage_path = hass.config.path(SHARED_DIR, USAGE_LIMITS_FILENAME)
    for key, name, icon, unit, state_cls, device_cls, period, value_key in USAGE_LIMIT_TYPES:
        entities.append(
            BruhClaudeUsageLimitSensor(
                config_entry=config_entry,
                usage_path=usage_path,
                sensor_key=key,
                sensor_name=name,
                sensor_icon=icon,
                sensor_unit=unit,
                sensor_state_class=state_cls,
                sensor_device_class=device_cls,
                period_key=period,
                value_key=value_key,
            )
        )

    # Why the four above are unavailable, when they are. Four entities that
    # vanish with no stated reason send people to redo a working sign-in;
    # this one never goes unavailable, because its whole job is to be
    # readable at the moment the others are not.
    entities.append(
        BrainUsageTrackerSensor(config_entry=config_entry, usage_path=usage_path)
    )

    # What brAIn knows, and when it last learned something.
    entities.append(BrainFactsSensor(config_entry))
    entities.append(BrainLastLearnedSensor(config_entry))

    # What brAIn thinks is broken, countable from an automation.
    entities.append(BrainOpenFindingsSensor(config_entry))

    # Whether brAIn itself is working. Same reasoning as the usage tracker
    # sensor above and the same rule: it never goes unavailable, because
    # its whole job is to be readable at the moment nothing else is.
    entities.append(BrainHealthSensor(config_entry))

    # What brAIn reads the house as doing right now. Same rule as the two
    # above: it never goes unavailable, and a stale reading is `unknown`.
    entities.append(BrainHouseSensor(config_entry))

    # Is brAIn working: the panel's status line, one state for Home
    # Assistant — Watching / Paused / Needs restart / Signed out /
    # Degraded. Same rule again, and stale is `unknown`.
    entities.append(BrainStatusSensor(config_entry))

    # BRUH Browser's status, only where the add-on has run here (it wrote
    # its token). A first install needs brAIn reloaded to add it.
    if await hass.async_add_executor_job(
            os.path.exists, browser_token_path(hass)):
        entities.append(BrowserStatusSensor(config_entry))

    async_add_entities(entities, update_before_add=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _reading_age(data: dict[str, Any]) -> timedelta | None:
    """How long ago the tracker wrote this file, or None if it won't say."""
    when = _parse_timestamp(data.get("updated_at", ""))
    if when is None:
        return None
    return datetime.now(timezone.utc) - when


def _reset_time(value: str) -> datetime | None:
    """When a usage window resets, to the minute. The account answers the
    same reset a fraction of a second apart every time it is asked, and each
    of those would be a new state."""
    when = _parse_timestamp(value)
    return when and (when + timedelta(seconds=30)).replace(
        second=0, microsecond=0)


def _parse_timestamp(value: str) -> datetime | None:
    """Parse an ISO timestamp string to a timezone-aware datetime."""
    try:
        if isinstance(value, str):
            if value.endswith("Z"):
                value = value[:-1] + "+00:00"
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
    except (ValueError, TypeError):
        # An absent or unparseable timestamp is reported as no timestamp; the
        # sensor renders without one rather than going unavailable.
        pass
    return None


# ---------------------------------------------------------------------------
# Anthropic usage limit sensor entity
# ---------------------------------------------------------------------------

class BruhClaudeUsageLimitSensor(SensorEntity):
    """A sensor that reads real Anthropic account usage limits.

    Data is fetched by the add-on's usage-limits-tracker.py script,
    which queries the Anthropic API and writes to usage_limits.json.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True

    def __init__(
        self,
        config_entry: ConfigEntry,
        usage_path: str,
        sensor_key: str,
        sensor_name: str,
        sensor_icon: str,
        sensor_unit: str | None,
        sensor_state_class: SensorStateClass | None,
        sensor_device_class: SensorDeviceClass | None,
        period_key: str,
        value_key: str,
    ) -> None:
        self._usage_path = usage_path
        self._period_key = period_key
        self._value_key = value_key
        self._is_timestamp = sensor_device_class == SensorDeviceClass.TIMESTAMP
        self._attr_name = sensor_name
        self._attr_unique_id = f"{DOMAIN}_{sensor_key}"
        self._attr_icon = sensor_icon
        self._attr_native_unit_of_measurement = sensor_unit
        self._attr_state_class = sensor_state_class
        self._attr_device_class = sensor_device_class
        self._attr_device_info = USAGE_DEVICE_INFO
        self._attr_native_value: float | int | datetime | None = None
        self._usage_data: dict[str, Any] = {}

    @property
    def available(self) -> bool:
        """Return True if the usage data is available, current, and clean."""
        if not self._usage_data:
            return False
        if "error" in self._usage_data:
            return False
        if self._period_key not in self._usage_data:
            return False
        age = _reading_age(self._usage_data)
        return age is not None and age < USAGE_STALE_AFTER

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose extra detail from the usage limits data."""
        attrs: dict[str, Any] = {}
        period_data = self._period(self._usage_data)

        # Include the complementary field as an attribute
        if self._value_key == "utilization":
            resets_at = _reset_time(period_data.get("resets_at"))
            if resets_at:
                attrs["resets_at"] = resets_at.isoformat()
        elif self._value_key == "resets_at":
            util = period_data.get("utilization")
            if util is not None:
                attrs["utilization"] = util

        # Data source info
        source = self._usage_data.get("source")
        if source:
            attrs["data_source"] = source

        error = self._usage_data.get("error")
        if error:
            attrs["error"] = error

        return attrs

    async def async_update(self) -> None:
        """Read the usage limits file and update the sensor value."""
        data = await self.hass.async_add_executor_job(self._read_usage)
        if data is None:
            # File deleted or unreadable: go unavailable (like the pool
            # binary_sensor does) instead of reporting the last value as
            # live data forever.
            self._usage_data = {}
            self._attr_native_value = None
            return
        self._usage_data = data
        value = self._period(data).get(self._value_key)
        # No value is no value: between two session windows Anthropic sends
        # no reset time, and the last one kept here was a time gone by.
        if value is not None and self._is_timestamp:
            value = _reset_time(value)
        self._attr_native_value = value

    def _period(self, data: dict) -> dict:
        """This sensor's window, which the account may answer with null."""
        found = data.get(self._period_key)
        return found if isinstance(found, dict) else {}

    def _read_usage(self) -> dict | None:
        """Read the usage limits JSON file from disk."""
        if not os.path.isfile(self._usage_path):
            return None
        try:
            with open(self._usage_path) as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            _LOGGER.debug("Could not read usage limits: %s", exc)
            return None


# What the Usage tracker sensor can say, as an ENUM so Home Assistant shows
# each in words (entity.sensor.usage_tracker.state in strings.json) while
# the stored state stays the tracker's own code — automations key on it.
# Read off the two places that write it: the tracker
# (brain/scripts/usage-limits-tracker.py — its AUTH_PROBLEMS, ERROR_DETAIL,
# SCOPE_ERROR, REFRESH_PENDING and the codes its failure paths return) and
# this sensor's own three (`ok`, `stale`, `not_running`). The tracker
# writes `http_<status>` for any status the endpoint answers, so the ones a
# real endpoint sends are listed; anything else — a status nobody listed,
# or an error string the API body carried — is `other`, with the raw code
# kept in the `code` attribute, because an ENUM state outside its options
# is an error in Home Assistant and this sensor's job is to be readable
# when the others are not. `tests/test_usage_tracker_sensor.py` holds the
# list against the tracker.
USAGE_TRACKER_OTHER = "other"
USAGE_TRACKER_STATES = (
    "ok",
    "stale",
    "not_running",
    "no_oauth_token",
    "api_key_has_no_usage_limits",
    "http_401",
    "http_403",
    "oauth_token_lacks_usage_scope",
    "oauth_token_awaiting_refresh",
    "oauth_renewal_rate_limited",
    "http_429",
    "network_error",
    "invalid_response",
    "tracker_error",
    "http_400",
    "http_404",
    "http_408",
    "http_500",
    "http_502",
    "http_503",
    "http_504",
    "http_529",
    USAGE_TRACKER_OTHER,
)


class BrainUsageTrackerSensor(SensorEntity):
    """Whether the usage tracker is working, and what stopped it if not.

    States are the tracker's own vocabulary, so the state answers the
    question instead of prompting another one:

      ``ok``                            reporting real numbers
      ``no_oauth_token``                nobody has signed in yet
      ``api_key_has_no_usage_limits``   signed in with an API key, which
                                        bills per token and has no window
      ``http_401``                      the token was found and refused
      ``oauth_token_lacks_usage_scope``
                                        the token runs Claude but may not
                                        read usage limits — `ha login` is
                                        built on `claude setup-token`,
                                        which mints a token without the
                                        `user:profile` scope this endpoint
                                        requires; the panel's own "Sign in
                                        to your Claude account" asks for it
      ``oauth_token_awaiting_refresh``
                                        the account sign-in's access token
                                        has lapsed and the tracker could
                                        not renew it on this poll — it
                                        renews it itself, so nothing is
                                        wrong for a poll or two and the
                                        remedy is to do nothing. One that
                                        stands for hours is the tracker
                                        unable to renew, and the panel's
                                        diagnostics say so rather than
                                        keep calling it fine. Before the
                                        tracker renewed anything, the
                                        search fell through such a token to
                                        an older `ha login` one and
                                        reported that one's scope refusal,
                                        which is why signing in again
                                        seemed never to help
      ``oauth_renewal_rate_limited``
                                        the account sign-in's access token
                                        has lapsed and Anthropic is rate
                                        limiting the tracker's renewal of
                                        it — nothing is wrong with the
                                        sign-in; the tracker waits longer
                                        each time it is refused and the
                                        figures come back once one goes
                                        through
      ``http_403``                      refused permission, no reason
                                        given — usually the same thing,
                                        unattributed
      ``http_429``                      the usage endpoint is rate-limiting
                                        the poll — nothing to do with the
                                        account's own usage; brAIn backs off
      ``network_error`` / ``http_5xx``  Anthropic unreachable right now
      ``stale``                         last reading is too old to trust,
                                        and the tracker recorded no reason
      ``not_running``                   no file at all — tracker never wrote

    A status the tracker can gloss arrives with a ``detail`` attribute, and
    the codes that most need one are the codes people read as something
    else: ``http_429`` is the endpoint's limit, not a usage cap, and
    ``oauth_token_lacks_usage_scope`` is a sign-in that works everywhere
    except here — retrying it, or re-running the command that created it,
    can never clear it.

    A reading that went stale *because* the tracker is waiting out a
    failure reports that failure, not ``stale``: the tracker leaves
    ``last_error`` beside a reading it deliberately did not overwrite, and
    the moment the reading ages out is exactly the moment the reason is
    needed. During a 429 backoff — whose waits are longer than the
    staleness window on purpose — that is the difference between four
    sensors going unavailable with an explanation and without one. While
    the reading is still fresh the failure is a ``note``, because the
    numbers on show are still the honest answer. ``next_attempt_at`` says
    when the tracker will ask again, in every state that has one.

    It is an ENUM sensor (where the core has one) with the
    ``usage_tracker`` translation key, so the UI shows each state in words
    while the stored state stays the code above. A code not in
    ``USAGE_TRACKER_STATES`` is ``other``; the raw code is always in the
    ``code`` attribute, which is what an automation should read when it
    needs the tracker's exact word.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Usage tracker"
    _attr_translation_key = "usage_tracker"
    _attr_icon = "mdi:cloud-question-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_info = USAGE_DEVICE_INFO

    def __init__(self, config_entry: ConfigEntry, usage_path: str) -> None:
        self._entry = config_entry
        self._usage_path = usage_path
        self._attr_unique_id = f"{DOMAIN}_usage_tracker_status"
        # An ENUM where the core has one (`BrainStatusSensor`'s rule), so
        # the state shows in words; an older core gets the raw code as it
        # always did, and `_publish` leaves an unlisted code alone there.
        self._enum = getattr(SensorDeviceClass, "ENUM", None) is not None
        if self._enum:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(USAGE_TRACKER_STATES)
        self._attr_native_value = "not_running"
        self._attrs: dict[str, Any] = {}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    def _publish(self, code: str, attrs: dict[str, Any]) -> None:
        """Set the state to `code`, and the raw code beside it.

        `code` is always in the attributes, so an automation can read the
        tracker's own word whatever the state shows; a code the enum does
        not list is `other` rather than a state Home Assistant would refuse.
        """
        attrs["code"] = code
        if self._enum and code not in USAGE_TRACKER_STATES:
            code = USAGE_TRACKER_OTHER
        self._attr_native_value = code
        self._attrs = attrs

    async def async_update(self) -> None:
        data = await self.hass.async_add_executor_job(self._read)
        if data is None:
            self._publish("not_running",
                          {"detail": "the tracker has not written a reading yet"})
            return

        attrs: dict[str, Any] = {}
        next_attempt = data.get("next_attempt_at")
        if next_attempt:
            attrs["next_attempt_at"] = next_attempt

        error = data.get("error")
        if error:
            detail = data.get("detail")
            if detail:
                attrs["detail"] = str(detail)
            self._publish(str(error), attrs)
            return

        last_error = data.get("last_error")
        last_error = last_error if isinstance(last_error, str) else None
        last_detail = data.get("last_error_detail")

        age = _reading_age(data)
        if age is None or age >= USAGE_STALE_AFTER:
            # Said only here: a time that moves with every reading that worked
            # is a database row for each, and `ok` already says it is recent.
            if data.get("updated_at"):
                attrs["last_updated"] = data["updated_at"]
            # Stale with a recorded reason IS that reason — "stale" alone is
            # the state that sent people here not understanding why.
            if last_error:
                code = last_error
                if last_detail:
                    attrs["detail"] = str(last_detail)
            else:
                code = "stale"
        else:
            code = "ok"
            if last_error:
                attrs["note"] = (
                    f"last poll failed ({last_error}); showing the previous "
                    "reading until it ages out"
                )
                if last_detail:
                    attrs["detail"] = str(last_detail)
        self._publish(code, attrs)

    def _read(self) -> dict | None:
        if not os.path.isfile(self._usage_path):
            return None
        try:
            with open(self._usage_path) as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            _LOGGER.debug("Could not read usage limits: %s", exc)
            return None
        return data if isinstance(data, dict) else None


# ---------------------------------------------------------------------------
# Is brAIn working
# ---------------------------------------------------------------------------

# The panel says how long its own answer is good for; this is only the
# fallback for a mirror written by a version that did not.
HEALTH_STALE_AFTER_H = 2.5


class BrainHealthSensor(SensorEntity):
    """Whether brAIn is working, and the sentence for what is not.

    Its state is one of ``ok`` / ``degraded`` / ``failed`` and its
    attributes carry the reason, the thing to do about it, and everything
    else that is wrong underneath.

    Two rules, both learned from the usage sensors.

    **It never goes unavailable.** Home Assistant hides the attributes of
    an unavailable entity, so an entity that vanishes takes its own
    explanation with it — and this is the entity somebody looks at
    precisely when the others have gone. A panel that has published
    nothing is a state (``failed``), not an absence.

    **A stale verdict is not a healthy one.** The panel rewrites this file
    after every checks pass and hourly in between, so a file that has
    stopped changing means the panel has stopped running, and serving its
    last good answer would be a reading nothing can correct. The
    freshness window comes out of the file itself rather than being
    agreed twice.

    The verdict is computed by the panel and read here, not recomputed:
    the panel, this sensor, the settings dialog's Diagnostics section and
    `brain report` all answer "is brAIn working" out of one derivation.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Health"
    _attr_icon = "mdi:heart-pulse"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_info = SYSTEM_DEVICE_INFO

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_health"
        self._attr_native_value = "failed"
        self._attrs: dict[str, Any] = {}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    def _sync_repair(self, state: str, reason: str) -> None:
        """A verdict off `ok` is a Repairs entry; back to `ok` deletes it.

        The sensor is a number on a dashboard somebody has to look at;
        Settings → Repairs is where Home Assistant puts the things that
        need a person, and it is read by people who never open the brAIn
        panel. Not fixable — the fix is on the other side, in the panel's
        ⚙ → Diagnostics section, where the add-on has already written a file
        about it. A mirror that has never been published raises nothing:
        a stopped add-on is a decision, and a repair about it would be
        permanent for anybody who keeps the integration without the add-on.
        """
        try:
            if state == "ok":
                ir.async_delete_issue(self.hass, DOMAIN, "health_degraded")
                return
            text = (reason or "brAIn reports a problem").strip()
            if not text.endswith((".", "!", "?")):
                text += "."
            ir.async_create_issue(
                self.hass, DOMAIN, "health_degraded",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="health_degraded",
                translation_placeholders={"reason": text[:300]},
            )
        except Exception as exc:  # noqa: BLE001 — a repair must not fail the reading
            _LOGGER.debug("could not sync the health repair issue: %s", exc)

    async def async_update(self) -> None:
        path = self.hass.config.path(SHARED_DIR, DIAGNOSTICS_FILENAME)
        data, age_h = await self.hass.async_add_executor_job(self._read, path)
        if data is None:
            self._attr_native_value = "failed"
            self._attrs = {
                "reason": "brAIn has not published its state",
                "fix": "The add-on may be starting, stopped, or unable to "
                       "write to /config/.brain. Check that it is running.",
                "problem_count": 1,
            }
            return

        health = data.get("health")
        if not isinstance(health, dict):
            # A mirror written before the verdict existed. Reporting it as
            # healthy would be inventing an answer the writer never gave.
            self._attr_native_value = "failed"
            self._attrs = {
                "reason": "this version of brAIn does not report its health",
                "fix": "Update the add-on, or restart it if it has just been "
                       "updated, so the panel republishes.",
                "problem_count": 1,
            }
            return

        attrs: dict[str, Any] = {
            "reason": health.get("reason") or "",
            "fix": health.get("fix") or "",
            "problems": [p.get("what") for p in (health.get("problems") or [])
                         if isinstance(p, dict)],
        }
        attrs["problem_count"] = len(attrs["problems"])

        window = health.get("stale_after_h")
        window = window if isinstance(window, (int, float)) else HEALTH_STALE_AFTER_H
        if age_h is not None and age_h > window:
            self._attr_native_value = "failed"
            attrs["reason"] = "brAIn has stopped publishing its state"
            attrs["fix"] = (
                f"The last update was {status_mirror.ago(age_h * 3600)}. The "
                "panel writes this after every checks pass and hourly in "
                "between, so it is not running. Check the add-on is started.")
            attrs["problem_count"] += 1
            self._attrs = attrs
            self._sync_repair("failed", attrs["reason"])
            return

        state = health.get("state")
        self._attr_native_value = state if state in ("ok", "degraded", "failed") \
            else "failed"
        self._attrs = attrs
        # A pending integration restart already has a Repairs entry of its
        # own (the restart flow); a second one saying the same thing is one
        # fact read as two. The sensor still reads degraded.
        ids = {p.get("id") for p in (health.get("problems") or [])
               if isinstance(p, dict)}
        repair_state = "ok" if ids and ids <= {"restart"} \
            else str(self._attr_native_value)
        self._sync_repair(repair_state, str(attrs["reason"]))

    def _read(self, path: str) -> tuple[dict | None, float | None]:
        try:
            stat = os.stat(path)
            with open(path) as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            _LOGGER.debug("Could not read the diagnostics mirror: %s", exc)
            return None, None
        if not isinstance(data, dict):
            return None, None
        # The file's own mtime, not `generated_at`: a clock that has been
        # corrected leaves a stamp in the future, and a verdict that can
        # never go stale is a verdict nothing can correct.
        return data, max(0.0, (time.time() - stat.st_mtime) / 3600.0)


# ---------------------------------------------------------------------------
# Is brAIn working — the status line
# ---------------------------------------------------------------------------

def status_path(hass: HomeAssistant) -> str:
    return hass.config.path(SHARED_DIR, status_mirror.STATUS_FILENAME)


class BrainStatusSensor(SensorEntity):
    """`sensor.brain_status`: the status line the panel's Today screen shows.

    One of ``watching`` / ``paused`` / ``needs_restart`` / ``signed_out`` /
    ``degraded``, or ``unknown`` when the add-on has not published (or has
    stopped publishing) its status. The attributes carry the sentence the
    panel shows, when a pause ends and when brAIn last looked.

    Decided in the panel (`brain_status.derive`) and read here
    (`status_mirror.status`), so this sensor and the status line cannot
    disagree — the health sensor reading ``ok`` beside a Diagnostics
    section reading degraded is the drift it replaces as the one answer
    to "is brAIn working". It never goes unavailable: its job is to be
    readable at the moment nothing else is.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Status"
    _attr_translation_key = "status"
    _attr_icon = "mdi:brain"
    _attr_device_info = SYSTEM_DEVICE_INFO

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_status"
        # Asked for by name: the device's name would otherwise make it
        # `sensor.brain_system_status`. A registry entry already holding
        # the unique id keeps whatever id it has.
        self.entity_id = "sensor.brain_status"
        enum = getattr(SensorDeviceClass, "ENUM", None)
        if enum is not None:
            self._attr_device_class = enum
            self._attr_options = list(status_mirror.STATES)
        self._attr_native_value = "unknown"
        self._attrs: dict[str, Any] = {"reason": "not read yet"}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def async_update(self) -> None:
        try:
            state, attrs = await self.hass.async_add_executor_job(
                status_mirror.status, status_path(self.hass))
        except Exception:  # noqa: BLE001 — never take HA down over a sensor
            _LOGGER.debug("could not read the status mirror", exc_info=True)
            state, attrs = "unknown", {"reason": "the status could not be read"}
        self._attr_native_value = state
        self._attrs = attrs


# ---------------------------------------------------------------------------
# What the house is doing now
# ---------------------------------------------------------------------------

class BrainHouseSensor(SensorEntity):
    """`sensor.brain_house`: home, away, asleep, waking, guests or unknown.

    The state is brAIn's reading of what the house is doing, and the
    attributes carry the one sentence, the rooms in use, what is unusual
    together and why. Everything is decided by the add-on and read here
    (`house_state.read`), so the panel, the first look and an automation
    built on this sensor answer "what is the house doing" with one reading.

    It never goes unavailable, and a reading that has stopped being
    refreshed is `unknown` with the reason — never the last mode it saw,
    because an automation acting on a stale `away` is the one way this
    sensor could do harm.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    # The device carries the whole name: three devices were all called
    # "brAIn" (this one beside the conversation agents), which nobody can
    # tell apart in a device picker. Named after the device, the entity
    # still reads "brAIn House" and a new install still gets
    # `sensor.brain_house`.
    _attr_name = None
    _attr_icon = "mdi:home-search"
    _attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, "brain_house")},
        name="brAIn House",
        manufacturer="BRUH Automation",
        model="House situation",
    )

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_house"
        self._attr_native_value = "unknown"
        self._attrs: dict[str, Any] = {}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def async_update(self) -> None:
        path = self.hass.config.path(SHARED_DIR, SITUATION_FILENAME)
        try:
            state, attrs = await self.hass.async_add_executor_job(
                read_house_state, path)
        except Exception:  # noqa: BLE001 — never take HA down over a sensor
            _LOGGER.debug("could not read the house situation", exc_info=True)
            state, attrs = "unknown", {"reason": "the reading could not be read"}
        self._attr_native_value = state
        self._attrs = attrs


# ---------------------------------------------------------------------------
# Insight job sensor
# ---------------------------------------------------------------------------

class BruhClaudeInsightSensor(SensorEntity):
    """Holds the latest result of one insight job.

    State is the last successful run time; the generated markdown lives in
    attributes (kept out of the recorder — it can be sizeable and the live
    state machine is all a dashboard card needs).
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:lightbulb-on-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _unrecorded_attributes = frozenset({"markdown", "card_yaml"})

    def __init__(self, hass, config_entry: ConfigEntry, loader) -> None:
        self.hass = hass
        self._entry = config_entry
        self._loader = loader
        self._payload: dict[str, Any] = {}
        self._attr_name = "Insight"
        self._attr_unique_id = f"{config_entry.entry_id}_insight"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"insight_{config_entry.entry_id}")},
            name=config_entry.title,
            manufacturer="BRUH Automation",
            model="Claude Insight Job",
        )

    async def async_added_to_hass(self) -> None:
        # Restore the last persisted result so restarts don't blank the card
        payload = await self.hass.async_add_executor_job(
            self._loader, self.hass, self._entry.entry_id
        )
        if payload:
            self._apply(payload)
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_INSIGHT_UPDATE.format(self._entry.entry_id),
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self, payload: dict) -> None:
        # Must be a @callback: async_dispatcher_connect treats an
        # undecorated sync target as an executor job (HassJobType.Executor),
        # so async_write_ha_state() would run off the event loop and trip
        # HA's thread-safety guard. @callback runs it inline on the loop.
        self._apply(payload)
        self.async_write_ha_state()

    def _apply(self, payload: dict) -> None:
        # Errors keep the previous markdown so the card never goes blank
        previous_markdown = self._payload.get("markdown")
        merged = {**self._payload, **payload}
        if payload.get("error") and previous_markdown and not payload.get("markdown"):
            merged["markdown"] = previous_markdown
        self._payload = merged
        self._attr_native_value = _parse_timestamp(merged.get("last_success"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        opts = {**self._entry.data, **self._entry.options}
        # Short/readable first; the long blobs (full report, card YAML) last
        return {
            "preview": make_preview(self._payload.get("markdown")),
            "error": self._payload.get("error"),
            "duration_s": self._payload.get("duration_s"),
            "template": opts.get(CONF_INSIGHT_TEMPLATE),
            "markdown": self._payload.get("markdown"),
            "card_yaml": build_card_yaml(
                self.entity_id or "sensor.insight", self._entry.title
            ),
        }


# ---------------------------------------------------------------------------
# Learning sensors — memory made visible outside the panel
# ---------------------------------------------------------------------------

MEMORY_DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, "brain_memory")},
    name="brAIn Memory",
    manufacturer="BRUH Automation",
    model="Home memory",
)


class BrainFactsSensor(SensorEntity):
    """How much brAIn currently knows about this home.

    The same number House › What it knows shows as its total: the add-on
    counts its facts store (`facts_store.count`) and publishes the count
    in the status mirror, and this reads it. It used to count lines in the
    memory change log, which said 99 beside a panel saying 755. A mirror
    that is missing or stale is ``unknown`` with the reason, never a zero
    and never the old count.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Facts learned"
    _attr_icon = "mdi:brain"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "facts"
    _attr_device_info = MEMORY_DEVICE_INFO

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_facts_learned"
        self._attr_native_value = None
        self._reason = "not read yet"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"reason": self._reason} if self._reason else {}

    def update(self) -> None:
        try:
            value, reason = status_mirror.count(
                status_path(self.hass), "facts_count")
        except Exception:  # noqa: BLE001 — never take HA down over a sensor
            _LOGGER.debug("could not count learned facts", exc_info=True)
            value, reason = None, "the status file could not be read"
        self._attr_native_value = value
        self._reason = reason


class BrainOpenFindingsSensor(SensorEntity):
    """How many findings are waiting on the homeowner, with what they are.

    This exists to be *automatable* — the panel's badge answers the same
    question, but a badge cannot ring a phone at a sensible hour or sit on
    a dashboard. State is the open count; the attributes carry the severity
    split and the texts, because an automation that only knows "3" cannot
    put what is actually broken on a lock screen.

    Reads the mirror the add-on republishes on every findings change
    (`findings.py`); unavailable until the add-on has ever written one,
    which is what tells a fresh install apart from a clean bill of health.

    The STATE is the queue, the one count every panel surface reads
    (`queue_count` in the status mirror, rewritten every minute), and
    `by_kind` says what it is made of: findings, the ones brAIn has not
    looked at yet, questions, suggestions, updates and the rest, adding up
    to it. It read the findings mirror's own findings-only count,
    which is how one open question was a badge of 3 beside a sensor of 2.
    The findings alone ride as `findings_open`. A status file that is
    missing or stale is no number (unknown, with the reason), never the
    findings-only figure dressed as the queue.
    """

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Open findings"
    _attr_icon = "mdi:home-alert"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "findings"
    _attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, "brain_findings")},
        name="brAIn Findings",
        manufacturer="BRUH Automation",
        model="Home findings",
    )

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_open_findings"
        self._attr_native_value = 0
        self._state: dict[str, Any] | None = None
        self._by_kind: dict[str, int] = {}
        self._reason = ""

    @property
    def available(self) -> bool:
        return self._state is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self._state or {}
        by_sev = state.get("by_severity") or {}
        rows = state.get("findings") or []
        return {
            "by_kind": self._by_kind,
            "critical": int(by_sev.get("critical") or 0),
            "serious": int(by_sev.get("serious") or 0),
            "warning": int(by_sev.get("warning") or 0),
            "info": int(by_sev.get("info") or 0),
            "findings": [str(f.get("text") or "") for f in rows[:20]],
            "newest": str(rows[0].get("text") or "") if rows else None,
            "findings_open": int(state.get(
                "findings_open", state.get("open")) or 0),
            **({"reason": self._reason} if self._reason else {}),
        }

    def update(self) -> None:
        from .findings import read_findings_state
        try:
            state = read_findings_state(self.hass)
        except Exception:  # noqa: BLE001 — never take HA down over a sensor
            _LOGGER.debug("could not read the findings mirror", exc_info=True)
            return
        if state is None:
            # Never written (fresh install / add-on predates the mirror):
            # stay/go unavailable rather than claiming a clean house.
            self._state = None
            return
        self._state = state
        try:
            value, kinds, reason = status_mirror.queue(status_path(self.hass))
        except Exception:  # noqa: BLE001 — never take HA down over a sensor
            value, kinds, reason = None, {}, "the status file could not be read"
        self._attr_native_value = value
        self._by_kind = kinds
        self._reason = reason


class BrainLastLearnedSensor(SensorEntity):
    """When brAIn last learned something, with what it was."""

    _attr_has_entity_name = True
    _attr_should_poll = True
    _attr_name = "Last learned"
    _attr_icon = "mdi:lightbulb-on-10"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_device_info = MEMORY_DEVICE_INFO

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_last_learned"
        self._attr_native_value = None
        self._facts: list[str] = []

    @property
    def extra_state_attributes(self) -> dict:
        return {"facts": self._facts, "latest": self._facts[-1] if self._facts else None}

    def update(self) -> None:
        from .learning import last_learned
        try:
            when, facts = last_learned(self.hass)
            self._attr_native_value = when
            self._facts = facts
        except Exception:  # noqa: BLE001
            _LOGGER.debug("could not read the memory change log", exc_info=True)


# ---------------------------------------------------------------------------
# BRUH Browser: idle, running, waiting on you, done, failed
# ---------------------------------------------------------------------------

BROWSER_DEVICE = DeviceInfo(
    identifiers={(DOMAIN, "bruh_browser")}, name="BRUH Browser",
    manufacturer="BRUH Automation", model="BRUH Browser add-on")
BROWSER_TTL_S = 20


def browser_token_path(hass: HomeAssistant) -> str:
    return hass.config.path(browser_status.TOKEN_DIR,
                            browser_status.TOKEN_FILENAME)


def _read_token(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


async def async_browser_snapshot(hass: HomeAssistant) -> tuple[str, dict]:
    """One read of BRUH Browser's errand list, shared by its two entities
    for a few seconds. Never raises; a failure is `unknown` and why."""
    cache = hass.data.setdefault(DOMAIN, {}).setdefault("_browser_snapshot", {})
    if cache.get("at") and time.monotonic() - cache["at"] < BROWSER_TTL_S:
        return cache["value"]
    try:
        from homeassistant.components.hassio import get_addons_info
        from homeassistant.helpers.aiohttp_client import async_get_clientsession
        base, why = browser_status.base_url(get_addons_info(hass))
        token = await hass.async_add_executor_job(
            _read_token, browser_token_path(hass))
        if base is None:
            value = browser_status.unknown(why)
        elif not token:
            value = browser_status.unknown("BRUH Browser has not written its token yet")
        else:
            async with async_get_clientsession(hass).get(
                    f"{base}/api/tasks",
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    value = browser_status.unknown(
                        f"BRUH Browser answered {resp.status}")
                else:
                    body = await resp.json(content_type=None)
                    rows = body.get("tasks") if isinstance(body, dict) else None
                    value = (browser_status.derive(rows) if isinstance(rows, list)
                             else browser_status.unknown(
                                 "BRUH Browser's answer could not be read"))
    except Exception:  # noqa: BLE001 — never take HA down over a sensor
        _LOGGER.debug("could not read BRUH Browser's status", exc_info=True)
        value = browser_status.unknown("BRUH Browser could not be reached")
    cache.update(at=time.monotonic(), value=value)
    return value


class BrowserStatusSensor(SensorEntity):
    """`sensor.bruh_browser_status`: idle / running / needs_you / done /
    failed / stopped (or unknown, with a reason); how an errand ended is the
    state for an hour, then idle. Attributes, kept: when the last errand
    finished, its step count, whether it bought anything, its title (the
    person's words, from BRUH Browser 0.4.4), store, a one-sentence outcome,
    how it ended and whether it is findings only. Read-only, and never the
    errand's report (`browser_status`)."""

    _attr_has_entity_name = False
    _attr_should_poll = True
    _attr_name = "BRUH Browser status"
    _attr_icon = "mdi:web"
    _attr_device_info = BROWSER_DEVICE

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._attr_unique_id = f"{DOMAIN}_browser_status"
        self.entity_id = "sensor.bruh_browser_status"
        enum = getattr(SensorDeviceClass, "ENUM", None)
        if enum is not None:
            self._attr_device_class = enum
            self._attr_options = list(browser_status.STATES)
        self._attr_native_value = "unknown"
        self._attrs: dict[str, Any] = {"reason": "not read yet"}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def async_update(self) -> None:
        self._attr_native_value, self._attrs = await async_browser_snapshot(
            self.hass)
