"""Appliance list over REST, live appliance state over the websocket."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
import contextlib
from dataclasses import asdict, dataclass, field, fields
from dataclasses import replace
from datetime import datetime, timedelta
import json
import logging
import os
import time
from typing import TYPE_CHECKING, Any, TypeVar

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .api import (
    ApplianceSocket,
    BrevilleAuthError,
    BrevilleClient,
    BrevilleError,
    StopRecipeReason,
    parse_message,
)
from .appliance import (
    FINISH_WAIT_MODELS,
    MODELS,
    ApplianceStatus,
    CookSettings,
    CookState,
    StateTracker,
    build_edit,
    build_finish_wait,
    build_manual_steps,
    build_next_step,
    default_settings,
    firmware_for,
    parse_status,
)
from .const import (
    APPLIANCE_REFRESH_INTERVAL,
    BRAND_SAGE,
    CONF_ALLOW_UNTESTED_CONTROL,
    CONF_BRAND,
    CONF_SHOW_SIDEBAR_PANEL,
    DEFAULT_SHOW_SIDEBAR_PANEL,
    DOMAIN,
    MESSAGE_LOG_SIZE,
    WS_RECONNECT_FACTOR,
    WS_RECONNECT_MAX,
    WS_RECONNECT_MIN,
    WS_RENEW_GRACE,
)

from .presets import Preset, applied_settings

if TYPE_CHECKING:
    from . import BrevilleConfigEntry

_LOGGER = logging.getLogger(__name__)
_T = TypeVar("_T")

# What survives a restart of Home Assistant: each appliance's last contact, last
# temperature, last error, last cook and the next cook's settings, and since when
# it has been watched without being heard from, so an appliance that is offline after a restart
# still says them and its Problem sensor reads as it did.
STORE_VERSION = 1
STORE_SAVE_DELAY = 5
# How long a start from Home Assistant waits for its cook to be seen. The cloud
# can accept a start the appliance never begins (an oven left waiting for Start
# on its panel); a cook seen after this was started somewhere else.
START_WAIT = timedelta(minutes=15)
# Where a cook's settings came from when Home Assistant did not start it.
STARTED_ELSEWHERE = "started on the appliance or in the app"
# What the status says of the last cook when there is none to tell: none seen
# while the appliance was in contact, or, when it has never been heard from,
# that whether it cooked is not known. A value, like a state; the reason is a
# sentence of its own (cook_note).
NO_COOK_YET = "no cook yet"
NO_COOK_KNOWN = "unknown"
NO_COOK_KNOWN_NOTE = "It has not been heard from yet, so no cook could be seen."
# An appliance out of contact with a cook open, or with the sign-in refused,
# turns its Problem sensor on after this long: longer than a Wi-Fi blip, short
# enough that a cook left running is noticed.
OFFLINE_PROBLEM_AFTER = timedelta(minutes=10)
# The controls (switches, buttons, selects, numbers) in the order they are
# named, and the ones that set the next cook rather than act on the appliance.
CONTROL_ORDER = (
    "preset", "oven_mode", "target_temperature", "cook_time", "convection", "level",
    "frozen", "keep_warm", "auto_start_timer", "cook", "continue",
)
NEXT_COOK_CONTROLS = frozenset(CONTROL_ORDER) - {"cook", "continue"}
# How often that is looked at: nothing else happens to an appliance that went quiet.
OFFLINE_CHECK = timedelta(minutes=1)
# Where the add-on reads how each account stands (its log is not Home
# Assistant's): one file per config entry, no email and no token in it.
ACCOUNT_DIR = ".bruh_cooking/accounts"

# The account sensor's states.
CONNECTION_CONNECTED = "connected"
CONNECTION_DOWN = "not_connected"
CONNECTION_SIGN_IN_REFUSED = "sign_in_refused"
CONNECTION_STATES = [CONNECTION_CONNECTED, CONNECTION_DOWN, CONNECTION_SIGN_IN_REFUSED]


def account_file(hass: HomeAssistant, entry_id: str) -> str:
    return hass.config.path(ACCOUNT_DIR, f"{entry_id}.json")


def account_identifier(entry_id: str) -> tuple[str, str]:
    """The account device's identifier: never an appliance's serial."""
    return (DOMAIN, f"account_{entry_id}")


def device_for(hass: HomeAssistant, serial: str) -> dr.DeviceEntry | None:
    """The device registered for an appliance's serial.

    Read from the lists of this integration's own devices: Home Assistant is
    retiring the registry's identifier lookup.
    """
    registry = dr.async_get(hass)
    for entry in hass.config_entries.async_entries(DOMAIN):
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            if (DOMAIN, serial) in device.identifiers:
                return device
    return None


def sidebar_panel_enabled(entry: ConfigEntry) -> bool:
    """The sidebar panel shows the entry's appliances unless it's turned off."""
    return entry.options.get(CONF_SHOW_SIDEBAR_PANEL, DEFAULT_SHOW_SIDEBAR_PANEL) is not False


@dataclass
class Appliance:
    """One supported appliance and its latest state."""

    serial: str
    model: str
    name: str | None
    item_number: str | None
    settings: CookSettings
    state: dict[str, Any] = field(default_factory=dict)
    status: ApplianceStatus = field(default_factory=ApplianceStatus)
    # False once the appliance list no longer includes it.
    on_account: bool = True
    # Raw websocket messages, newest last, for diagnostics.
    messages: deque[dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=MESSAGE_LOG_SIZE)
    )
    # When the appliance last reported itself online (in contact): how long it
    # has been out of contact is counted from here (out_of_contact_since).
    last_contact: datetime | None = None
    # The temperature it last reported while in contact (None when it reported
    # none, as an idle oven does): what the Temperature sensor keeps, marked as
    # old, while the appliance is offline.
    last_temp_c: float | None = None
    # The error it last reported while in contact ("none" with none; None when
    # it has never been heard from): what the Error sensor and Problem keep
    # while it is offline, since an offline report carries no error.
    last_error: str | None = None
    # With no contact on record: since when BRUH Cooking has been watching for
    # it, kept across restarts so that how long it has been out of contact does
    # not start again at each one.
    watched_since: datetime | None = None
    # The latest cook seen: when it started and ended, what it was set to and
    # where those settings came from, and when it was due to finish, once known.
    last_cook: dict[str, Any] | None = None
    # The appliance's own id for that cook, to tell it from a new one when
    # contact comes back.
    last_cook_id: str | None = None
    # The preset the panel last filled the cook settings from, and the settings
    # it made: the next cook is that preset's only while they are unchanged.
    settings_preset: tuple[str, CookSettings] | None = None
    # The settings came from the record above, so the controls' own last states
    # are not read back into them (may_restore_settings).
    settings_kept: bool = False


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="seconds") if moment else None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    moment = dt_util.parse_datetime(value)
    return dt_util.as_utc(moment) if moment is not None and moment.tzinfo else None


def _ago(seconds: float) -> str:
    """How long, in words a person reads: "under a minute", "12 min", "3 h 5 min", "2 days"."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    return f"{hours // 24} days"


def _clock(moment: datetime, now: datetime) -> str:
    """When, for a sentence read now: "at 17:37", "yesterday at 17:37", "on 12 Dec at 17:37".

    The house's zone, and the day said whenever it is not today, so the time
    cannot point at the wrong day. Only for text worked out as it is read
    (`offline_report(live=True)`); a state attribute keeps a timestamp instead.
    """
    local, today = dt_util.as_local(moment), dt_util.as_local(now).date()
    clock = f"at {local:%H:%M}"
    if local.date() == today:
        return clock
    if (today - local.date()).days == 1:
        return f"yesterday {clock}"
    return f"on {local.day} {local:%b} {clock}"


def listed(names: list[str]) -> str:
    """Names in a sentence: "A", "A and B", "A, B and C"."""
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def control_name(entity: Any) -> str:
    """A control's name as a person sees it, without the appliance's: theirs if they renamed it."""
    entry = entity.registry_entry
    if entry is not None and entry.name:
        return entry.name
    name = entity.name
    return name if isinstance(name, str) and name else entity.key.replace("_", " ").capitalize()


def house_time(moment: datetime | None) -> str | None:
    """A moment as a state attribute or an answer carries it: an ISO timestamp in the house's zone.

    With its offset, so Home Assistant shows it in the house's zone and a
    reader of the raw value sees the house's clock, not UTC. Never put into a
    sentence: a time in text is frozen in one zone and one day.
    """
    if moment is None:
        return None
    return dt_util.as_local(moment).isoformat(timespec="seconds")


class BrevilleCoordinator(DataUpdateCoordinator[dict[str, Appliance]]):
    """Keeps every appliance on the account up to date."""

    config_entry: BrevilleConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BrevilleConfigEntry, client: BrevilleClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=APPLIANCE_REFRESH_INTERVAL,
        )
        self.client = client
        self.appliances: dict[str, Appliance] = {}
        self.connected = False
        self._tracker = StateTracker()
        self._socket: ApplianceSocket | None = None
        # While a connection that closed is being opened again (_connection_closed):
        # when it closed, and the way to end the wait.
        self._renewal: tuple[datetime, Callable[[], None]] | None = None
        # Breville turning the sign-in down, as last observed.
        self.auth_failed = False
        # The account as last read: when the appliance list last came back, and
        # the appliances on it this integration does not drive, with the reason.
        self.last_poll: datetime | None = None
        self.not_driven: list[dict[str, str]] = []
        self._reported: tuple[Any, ...] | None = None
        self._account_pending: dict[str, Any] | None = None
        self._account_writing = False
        # Where a start's settings came from and when it was sent, held until
        # the cook it starts is seen, for START_WAIT at most (async_start_cook).
        self._pending_start: dict[str, tuple[str, datetime]] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}.appliances"
        )
        self._remembered: dict[str, Any] = {}
        # When this run began watching: an appliance found in this run and never
        # heard from is watched from here (Appliance.watched_since).
        self.watching_since = dt_util.utcnow()
        # The appliances whose Problem sensor is on for being out of contact.
        self._offline_problems: frozenset[str] = frozenset()
        # Each appliance's controls by key, as Home Assistant added them (add_control).
        self._controls: dict[str, dict[str, Any]] = {}

    async def async_load_remembered(self) -> None:
        """Read what an earlier run kept: the last contact and last cook per appliance."""
        data = await self._store.async_load()
        self._remembered = data if isinstance(data, dict) else {}

    async def async_save_remembered(self) -> None:
        """Write what is kept now, rather than after the save delay (the entry is unloading)."""
        if self._remembered:
            await self._store.async_save(dict(self._remembered))

    @callback
    def _remember(self, appliance: Appliance) -> None:
        self._remembered[appliance.serial] = {
            "last_contact": _iso(appliance.last_contact),
            "last_cook": appliance.last_cook,
            "cook_id": appliance.last_cook_id,
            "temperature_c": appliance.last_temp_c,
            "error": appliance.last_error,
            "watched_since": _iso(appliance.watched_since),
            "settings": asdict(appliance.settings),
        }
        self._store.async_delay_save(lambda: dict(self._remembered), STORE_SAVE_DELAY)

    @callback
    def keep_settings(self, appliance: Appliance) -> None:
        """The next cook's settings changed: keep them for the next run."""
        self._remember(appliance)

    def may_restore_settings(self, appliance: Appliance) -> bool:
        """Whether the controls' last states may fill in the next cook's settings:
        only when the record has none (one written before it kept them) and no
        cook was open. While one is, the controls show that cook, so a restart
        would make its temperature and the minutes it had left the next cook's.
        """
        cook = appliance.last_cook
        return not appliance.settings_kept and (cook is None or bool(cook.get("ended_at")))

    @callback
    def adopt_last_state(self, appliance: Appliance, attributes: Mapping[str, Any]) -> None:
        """Fill in what the integration's own record lacks from the status sensor's
        last state, which Home Assistant keeps across restarts (RestoreEntity).

        The record is written only when something is seen, so an appliance
        already offline when it started to be kept (or a record lost with its
        config entry) had none, and a restart dated the outage from then. Only
        what the record does not have is taken: it stays the authority.
        """
        changed = False
        if appliance.last_contact is None and (
            contact := _parse_time(attributes.get("last_contact"))
        ) is not None:
            appliance.last_contact = contact
            changed = True
        if appliance.last_contact is None and (
            # Before not_seen_since, offline_since carried that time.
            since := _parse_time(attributes.get("not_seen_since") or attributes.get("offline_since"))
        ) is not None and (appliance.watched_since is None or since < appliance.watched_since):
            # Never heard from: out of contact since at least when it was watched
            # from in an earlier run.
            appliance.watched_since = since
            changed = True
        if appliance.last_cook is None and isinstance(
            summary := attributes.get("last_cook"), dict
        ) and (cook := self._cook_from_summary(summary)):
            appliance.last_cook = cook
            changed = True
        if changed:
            self._remember(appliance)

    @callback
    def adopt_last_error(self, appliance: Appliance, error: str, attributes: Mapping[str, Any]) -> None:
        """The Error sensor's last state, when the record has none and it was a
        reading (live, or kept from a known contact), not a blank."""
        if appliance.last_error is not None:
            return
        if attributes.get("stale") and not attributes.get("as_of"):
            return
        appliance.last_error = error
        self._remember(appliance)

    def _cook_from_summary(self, summary: Mapping[str, Any]) -> dict[str, Any]:
        """The kept last cook back from cook_summary's form of it."""
        cook: dict[str, Any] = {
            key: summary[key]
            for key in ("started_at", "ended_at", "finish_at", "settings_from")
            if isinstance(summary.get(key), str)
        }
        if not cook.get("started_at"):
            return {}
        cook.setdefault("ended_at", None)
        temperature, unit = summary.get("target_temperature"), summary.get("temperature_unit")
        if isinstance(temperature, (int, float)) and isinstance(unit, str):
            with contextlib.suppress(ValueError):
                cook["target_temperature_c"] = round(
                    TemperatureConverter.convert(temperature, unit, UnitOfTemperature.CELSIUS), 1
                )
        if isinstance(minutes := summary.get("duration_minutes"), (int, float)) and minutes > 0:
            cook["duration_s"] = int(minutes * 60)
        return cook

    @callback
    def _restore(self, appliance: Appliance) -> None:
        saved = self._remembered.get(appliance.serial)
        if not isinstance(saved, dict):
            return
        if isinstance(saved.get("last_contact"), str):
            appliance.last_contact = dt_util.parse_datetime(saved["last_contact"])
        if isinstance(saved.get("last_cook"), dict):
            appliance.last_cook = saved["last_cook"]
        if isinstance(saved.get("cook_id"), str):
            appliance.last_cook_id = saved["cook_id"]
        if isinstance(saved.get("temperature_c"), (int, float)):
            appliance.last_temp_c = float(saved["temperature_c"])
        if isinstance(saved.get("error"), str):
            appliance.last_error = saved["error"]
        if isinstance(saved.get("watched_since"), str):
            appliance.watched_since = dt_util.parse_datetime(saved["watched_since"])
        if isinstance(settings := saved.get("settings"), dict):
            known = {item.name for item in fields(CookSettings)}
            appliance.settings = replace(
                appliance.settings, **{k: v for k, v in settings.items() if k in known}
            )
            appliance.settings_kept = True

    def settings_source(self, appliance: Appliance) -> str:
        """Where the next cook's settings come from, in words."""
        if appliance.settings_preset is not None:
            name, made = appliance.settings_preset
            if made == appliance.settings:
                return f"the {name} preset"
        return "the cook settings in Home Assistant"

    def nothing_known(self, appliance: Appliance) -> bool:
        """Never heard from, in this run or one before it, and no cook kept: its
        Error and Cooking have nothing to say, so they read unknown."""
        return not appliance.last_cook and appliance.last_contact is None

    def cook_summary(self, appliance: Appliance) -> dict[str, Any] | str:
        """The last cook as a person reads it, in the house's unit; with none, whether that is known."""
        cook = appliance.last_cook
        if not cook:
            return NO_COOK_YET if appliance.last_contact is not None else NO_COOK_KNOWN
        out: dict[str, Any] = {
            key: house_time(_parse_time(cook[key])) or cook[key]
            for key in ("started_at", "ended_at", "finish_at")
            if cook.get(key)
        }
        if (celsius := cook.get("target_temperature_c")) is not None:
            unit = self.hass.config.units.temperature_unit
            out["target_temperature"] = round(
                TemperatureConverter.convert(celsius, UnitOfTemperature.CELSIUS, unit), 1
            )
            out["temperature_unit"] = unit
        if cook.get("duration_s"):
            out["duration_minutes"] = round(cook["duration_s"] / 60)
        # A cook kept by 0.1.9 named only its preset.
        if source := cook.get("settings_from") or (cook.get("preset") and f"the {cook['preset']} preset"):
            out["settings_from"] = source
        return out

    def cook_note(self, appliance: Appliance) -> str | None:
        """Why the last cook is not known, in a sentence; None when cook_summary says it all."""
        if self.nothing_known(appliance):
            return NO_COOK_KNOWN_NOTE
        return None

    @property
    def brand(self) -> str:
        """Breville or Sage, as the account was added: what the person calls it."""
        return "Sage" if self.config_entry.data.get(CONF_BRAND) == BRAND_SAGE else "Breville"

    # -- the account, for the account sensor and the add-on's log ------------

    @property
    def connection(self) -> str:
        if self.auth_failed:
            return CONNECTION_SIGN_IN_REFUSED
        return CONNECTION_CONNECTED if self.connected else CONNECTION_DOWN

    def account_summary(self) -> dict[str, Any]:
        """How the account stands, in counts and names; never a credential or the email."""
        return {
            "connection": self.connection,
            "appliances_found": sum(1 for a in self.appliances.values() if a.on_account),
            "last_poll": self.last_poll.isoformat(timespec="seconds") if self.last_poll else None,
            "not_driven": [dict(item) for item in self.not_driven],
        }

    @callback
    def _account_changed(self) -> None:
        """Log the account once per change, and write it where the add-on reads it."""
        summary = self.account_summary()
        key = (summary["connection"], summary["appliances_found"], tuple(
            (item["name"], item["reason"]) for item in self.not_driven
        ))
        if key != self._reported:
            self._reported = key
            _LOGGER.info(
                "%s account: %s, %d appliance(s) found%s",
                self.brand,
                summary["connection"].replace("_", " "),
                summary["appliances_found"],
                "".join(f"; not driven: {item['name']}, {item['reason']}" for item in self.not_driven),
            )
        # One writer at a time, newest last: the report is written in the executor.
        self._account_pending = {
            **summary, "brand": self.brand, "written_at": dt_util.utcnow().isoformat(timespec="seconds"),
        }
        if not self._account_writing:
            self._account_writing = True
            # The entry's own task: unloading waits for it, so removing the entry
            # deletes the report after the last write.
            self.config_entry.async_create_task(
                self.hass, self._write_account(), f"{DOMAIN} account report"
            )

    async def _write_account(self) -> None:
        path = account_file(self.hass, self.config_entry.entry_id)

        def write(data: dict[str, Any]) -> None:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(f"{path}.tmp", "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                os.replace(f"{path}.tmp", path)
            except OSError as err:
                _LOGGER.debug("Could not write the account report: %s", err)

        try:
            while (data := self._account_pending) is not None:
                self._account_pending = None
                await self.hass.async_add_executor_job(write, data)
        finally:
            self._account_writing = False

    @property
    def renewing(self) -> bool:
        """The live connection closed and is being opened again: still said to be
        connected, but nothing that happens now is seen until it is, so only a stop
        is sent (ensure_seen)."""
        return self._renewal is not None

    def in_contact(self, appliance: Appliance) -> bool:
        """The cloud is connected and the appliance reports itself online: its readings are live."""
        return self.connected and appliance.status.online

    def last_known(self, appliance: Appliance) -> dict[str, Any]:
        """What marks a reading kept from before contact was lost: it is old, and from when."""
        return {
            "stale": True,
            "as_of": house_time(appliance.last_contact),
        }

    def cook_open(self, appliance: Appliance) -> bool:
        """A cook is open: the appliance says so in contact; out of contact, the
        kept last cook has no end (the status object reads inactive offline, so
        it cannot answer this then)."""
        if self.in_contact(appliance):
            return appliance.status.active
        cook = appliance.last_cook
        return cook is not None and not cook.get("ended_at")

    def error(self, appliance: Appliance) -> str | None:
        """The error the appliance reports ("none" with none): live in contact;
        out of contact the last one it reported, None when it never has."""
        if self.in_contact(appliance):
            return appliance.status.error
        return appliance.last_error

    def out_of_contact_since(self, appliance: Appliance) -> datetime | None:
        """Since when nothing has been heard from it; None while it is in contact.

        Its last contact; with none, since when BRUH Cooking has been watching
        for it. A restart keeps both.
        """
        if self.in_contact(appliance):
            return None
        return appliance.last_contact or appliance.watched_since or self.watching_since

    def offline_problem(self, appliance: Appliance) -> str | None:
        """Why being out of contact is a problem ("sign_in_refused" or
        "lost_during_cook"), or None when it is not one.

        Most appliances are unplugged between cooks, so one that went quiet
        idle, or was never heard from, is only offline: Status says so, and
        why. Breville refusing the sign-in needs somebody whatever the
        appliance was doing, and so does a cook nobody can watch or stop.
        Past OFFLINE_PROBLEM_AFTER only, because a shorter drop is a blip;
        counted from out_of_contact_since, which a restart keeps.
        """
        since = self.out_of_contact_since(appliance)
        if since is None or dt_util.utcnow() - since < OFFLINE_PROBLEM_AFTER:
            return None
        if self.auth_failed:
            return "sign_in_refused"
        return "lost_during_cook" if self.cook_open(appliance) else None

    def _offline_flags(self) -> frozenset[str]:
        return frozenset(
            serial
            for serial, appliance in self.appliances.items()
            if appliance.on_account and self.offline_problem(appliance)
        )

    @callback
    def _note_offline(self) -> None:
        """What the entities show now, after any update."""
        self._offline_problems = self._offline_flags()

    @callback
    def _check_offline(self, _now: datetime | None = None) -> None:
        """Update the entities when an appliance crosses OFFLINE_PROBLEM_AFTER, and only then."""
        if self._offline_flags() != self._offline_problems:
            self.async_update_listeners()

    @callback
    def async_start_offline_watch(self) -> None:
        entry = self.config_entry
        entry.async_on_unload(self.async_add_listener(self._note_offline))
        entry.async_on_unload(
            async_track_time_interval(self.hass, self._check_offline, OFFLINE_CHECK)
        )

    @callback
    def add_control(self, appliance: Appliance, entity: Any) -> Callable[[], None]:
        """Know one of the appliance's controls by its key; returns the way to forget it."""
        controls = self._controls.setdefault(appliance.serial, {})
        controls[entity.key] = entity

        @callback
        def remove() -> None:
            if controls.get(entity.key) is entity:
                del controls[entity.key]

        return remove

    def controls(self, appliance: Appliance, keys: frozenset[str] | None = None) -> list[Any]:
        """The appliance's controls in CONTROL_ORDER that apply to its settings now
        (`applies`), only those in `keys` when given."""
        found = self._controls.get(appliance.serial, {})
        return [
            found[key]
            for key in CONTROL_ORDER
            if key in found and (keys is None or key in keys) and found[key].applies
        ]

    def controls_report(self, appliance: Appliance) -> dict[str, Any]:
        """Out of contact: which controls are unavailable and why, in words; empty in contact.

        An unavailable entity carries no attributes, so the reason cannot live
        on the control itself: the status sensor and get_status carry it. Read
        from each control's own `available`, so it names exactly what Home
        Assistant shows unavailable (the next cook's settings stay editable).
        """
        if self.in_contact(appliance):
            return {}
        off = [entity for entity in self.controls(appliance) if not entity.available]
        if not off:
            return {}
        names = listed([control_name(entity) for entity in off])
        if len(off) == 1:
            tail = "is unavailable while the appliance cannot be reached, and comes back by itself"
        else:
            tail = "are unavailable while the appliance cannot be reached, and come back by themselves"
        return {
            "unavailable_controls": [entity.entity_id for entity in off],
            "unavailable_controls_reason": f"{names} {tail} when it is back online.",
        }

    def offline_report(self, appliance: Appliance, *, live: bool = True) -> dict[str, Any] | None:
        """Why an appliance is offline, since when, and one thing to try; None while in contact.

        Decided from what is observed: Breville turning the sign-in down (an
        authentication error), the cloud connection being down (the websocket
        will not connect), or the connection being fine while the appliance
        reports itself offline. `since` is the last contact, as a timestamp
        in the house's zone. An appliance never seen online has none: `since`
        is None and `not_seen_since` is when BRUH Cooking started watching for
        it (`out_of_contact_since`; a restart keeps it), which is a bound and
        not the start of the outage, so the text says it has not been seen
        since then and gives no outage length. `live` text (an answer read
        now) says how long since the last contact and when that was (with the
        day when it is not today), worked out as it is read; a state
        attribute is written once and read later, so its text carries no
        duration and no clock time, which would be frozen in one zone and one
        day (only the date watching started, with its year).
        `to_try` is its own field, so an entity shows it on its own line.
        """
        since = self.out_of_contact_since(appliance)
        if since is None:
            return None
        if self.auth_failed:
            cause = "sign_in"
            lead = "The appliance cannot be reached"
            why = "Breville is not accepting the saved sign-in"
            fix = "Sign in again: open Settings > Devices & services > BRUH Cooking and choose Reconfigure or the sign-in notice."
        elif not self.connected:
            cause = "cloud"
            lead = "The appliance cannot be reached"
            why = "Home Assistant cannot reach Breville's cloud"
            fix = "Check that Home Assistant has internet access; it reconnects by itself."
        else:
            cause = "device"
            lead = "The appliance is not answering"
            why = "Breville's cloud is reachable and the sign-in works, so it is the appliance that is not connected"
            fix = f"Check that the appliance is plugged in and on Wi-Fi, and that the {self.brand} app shows it online."
        if appliance.last_contact is not None:
            if live:
                # Read now, so the length and the clock time in the house's
                # zone are right as it is read.
                now = dt_util.utcnow()
                seconds = max(0.0, (now - since).total_seconds())
                lead += f" and has not been heard from for {_ago(seconds)}: it was last seen {_clock(since, now)}"
        else:
            # Never seen online: `since` is when BRUH Cooking started watching
            # for it, not when it went offline, which was before then and is
            # not known, so no outage length is worked out from it. Live text
            # names the time; a state attribute only the date, with its year,
            # because "today" in a value written once would turn false.
            if live:
                started = _clock(since, dt_util.utcnow())
            else:
                local = dt_util.as_local(since)
                started = f"on {local.day} {local:%b %Y}"
            lead += (
                f" and has not been seen since BRUH Cooking started watching for it {started},"
                " so when it went offline is not known"
            )
        text = f"{lead}. {why}."
        cook = appliance.last_cook
        if cook is not None and not cook.get("ended_at"):
            text += " It was cooking when contact was lost, so whether it still is will be known when it answers."
        return {
            "cause": cause,
            # When it went offline: its last contact; None when it has never
            # been seen, because that is not known.
            "since": house_time(appliance.last_contact),
            # Never seen: when BRUH Cooking started watching for it, the only
            # time known, and not the start of the outage.
            "not_seen_since": None if appliance.last_contact is not None else house_time(since),
            "text": text,
            "to_try": fix,
        }

    def offline_attributes(self, appliance: Appliance) -> dict[str, Any]:
        """The offline report as state attributes (none while in contact).

        Written once and read later, so the text carries no duration and the
        time is `offline_since` (the last contact) or, never seen online,
        `not_seen_since`, each a timestamp.
        """
        report = self.offline_report(appliance, live=False)
        if report is None:
            return {}
        return {
            "offline_cause": report["cause"],
            "offline_since": report["since"],
            **({"not_seen_since": report["not_seen_since"]} if report["not_seen_since"] else {}),
            "offline_reason": report["text"],
            "offline_to_try": report["to_try"],
        }

    async def _async_update_data(self) -> dict[str, Appliance]:
        try:
            result = await self.client.get_appliances()
        except BrevilleAuthError as err:
            self._set_auth_failed(True)
            self._account_changed()
            raise ConfigEntryAuthFailed(str(err)) from err
        except (BrevilleError, aiohttp.ClientError, TimeoutError) as err:
            self._account_changed()
            raise UpdateFailed(f"Error fetching appliances: {err}") from err
        self._set_auth_failed(False)

        added = []
        listed: set[str] = set()
        not_driven: list[dict[str, str]] = []
        supported = ", ".join(sorted({info.product for info in MODELS.values()}))
        for raw in result["appliances"]:
            serial, model = raw.get("serialNumber"), raw.get("model")
            name = str(raw.get("name") or model or "An unnamed appliance")
            if not serial:
                not_driven.append({
                    "name": name,
                    "reason": "the account lists it without a serial number, so it cannot be told apart",
                })
                continue
            if model not in MODELS:
                not_driven.append({
                    "name": name,
                    "reason": f"model {model or 'unknown'} is not one BRUH Cooking drives ({supported})",
                })
                continue
            listed.add(serial)
            if (appliance := self.appliances.get(serial)) is None:
                appliance = self.appliances[serial] = Appliance(
                    serial, model, raw.get("name"), raw.get("itemNumber"),
                    default_settings(model),
                )
                self._restore(appliance)
                if appliance.last_contact is None and appliance.watched_since is None:
                    appliance.watched_since = self.watching_since
                    self._remember(appliance)
                _LOGGER.info("Found %s on the account", MODELS[model].product)
                added.append(appliance)
            elif raw.get("name") and raw["name"] != appliance.name:
                appliance.name = raw["name"]
                self._follow_name(appliance)
        # Appliances that left the account go unavailable; their devices can
        # then be deleted (async_remove_config_entry_device).
        for serial, appliance in self.appliances.items():
            appliance.on_account = serial in listed
        self.not_driven = not_driven
        self.last_poll = dt_util.utcnow()
        self._account_changed()
        if added and self._socket is not None and self._socket.connected:
            for appliance in added:
                await self._socket.subscribe(appliance.serial, appliance.model)
        return self.appliances

    @callback
    def _follow_name(self, appliance: Appliance) -> None:
        """The device takes a name changed in the app, unless a person named it in Home Assistant."""
        device = device_for(self.hass, appliance.serial)
        if device is not None and device.name != appliance.name and not device.name_by_user:
            dr.async_get(self.hass).async_update_device(device.id, name=appliance.name)

    async def async_remove_appliance(self, serial: str) -> None:
        """Forget an appliance whose device was deleted."""
        if self.appliances.pop(serial, None) is None:
            return
        if self._socket is not None and self._socket.connected:
            with contextlib.suppress(BrevilleError, aiohttp.ClientError):
                await self._socket.unsubscribe(serial)

    # -- websocket -----------------------------------------------------------

    @callback
    def async_start_websocket(self) -> None:
        entry = self.config_entry
        # Unloading ends the connection at once, and any wait for a new one.
        entry.async_on_unload(lambda: self._set_connected(False))
        entry.async_create_background_task(
            self.hass, self._live_connection(), f"{DOMAIN} websocket"
        )

    async def _live_connection(self) -> None:
        """The websocket's task, which ends only by being cancelled: the entry
        unloads, or Home Assistant stops (which unloads nothing)."""
        try:
            await self._run_websocket()
        finally:
            self._set_connected(False)

    async def _run_websocket(self) -> None:
        delay = WS_RECONNECT_MIN
        while True:
            socket = self.client.websocket()
            opened: float | None = None
            try:
                await socket.connect()
                self._socket = socket
                opened = time.monotonic()
                self._set_connected(True)
                delay = WS_RECONNECT_MIN
                for appliance in list(self.appliances.values()):
                    await socket.subscribe(appliance.serial, appliance.model)
                async for msg in socket.messages():
                    self._handle_message(msg)
                _LOGGER.debug("Websocket closed by the server")
            except BrevilleAuthError:
                if not self.auth_failed:
                    _LOGGER.warning("Breville session expired; re-authentication required")
                self._set_auth_failed(True)
                self._set_connected(False)
                self.config_entry.async_start_reauth(self.hass)
                # Tried again all the same: a refusal can pass by itself, and
                # nothing else would bring the connection back.
                delay = WS_RECONNECT_MAX
            except (BrevilleError, aiohttp.ClientError, TimeoutError) as err:
                _LOGGER.debug("Websocket error: %s", err)
            except Exception:  # keep the live connection alive whatever happens
                _LOGGER.exception("Unexpected error in the Breville websocket")
            finally:
                self._socket = None
                self._connection_closed(opened)
                await socket.close()
            await asyncio.sleep(delay)
            delay = min(delay * WS_RECONNECT_FACTOR, WS_RECONNECT_MAX)

    @callback
    def _connection_closed(self, opened: float | None) -> None:
        """A connection ended, or did not open (`opened` None): say it is down, unless
        it had stood WS_RENEW_GRACE or longer, which gives a new one that long to open.

        The cloud ends a healthy connection from time to time and takes the next
        one straight away: nobody has lost contact. One that closes soon after it
        opens gets no wait, so a connection that keeps closing shows as down.
        """
        if opened is None or not self.connected:
            return  # Already down, or the wait for a new one is running.
        if time.monotonic() - opened < WS_RENEW_GRACE:
            self._set_connected(False)
            return

        @callback
        def give_up(_now: datetime) -> None:
            self._set_connected(False)

        self._renewal = (
            dt_util.utcnow(), async_call_later(self.hass, WS_RENEW_GRACE, give_up)
        )

    @callback
    def _set_connected(self, connected: bool) -> None:
        now = dt_util.utcnow()
        if self._renewal is not None:
            # The wait is over. Down is down since the connection closed.
            now, cancel = self._renewal
            self._renewal = None
            cancel()
        if self.connected != connected:
            self.connected = connected
            _LOGGER.info(
                "Connection to Breville's cloud is %s", "up" if connected else "down"
            )
            if connected:
                self._set_auth_failed(False)
            else:
                for appliance in self.appliances.values():
                    if appliance.status.online:
                        # In contact until then: that is when it was last heard from.
                        appliance.last_contact = now
                        self._remember(appliance)
                    self._hold_finish(appliance, appliance.status)
            self._account_changed()
            self.async_update_listeners()
        elif connected:
            # A new connection in place of the last: the sign-in was accepted.
            self._set_auth_failed(False)

    @callback
    def _set_auth_failed(self, failed: bool) -> None:
        if self.auth_failed != failed:
            self.auth_failed = failed
            _LOGGER.info("Breville sign-in %s", "was refused" if failed else "works")
            self._account_changed()
            self.async_update_listeners()

    @callback
    def _track(self, appliance: Appliance, before: ApplianceStatus) -> None:
        """Log and remember what changed: online or offline, a cook starting or stopping."""
        status, now = appliance.status, dt_util.utcnow()
        product = MODELS[appliance.model].product
        if status.online:
            appliance.last_contact = now
            appliance.last_temp_c = status.current_temp_c
            appliance.last_error = status.error
        if status.online != before.online:
            _LOGGER.info("%s is %s", product, "online" if status.online else "offline")
            if not status.online:
                self._hold_finish(appliance, before)
        cook = appliance.last_cook
        open_cook = cook is not None and not cook.get("ended_at")
        # An error is not the end of a cook: the appliance stops in it with the
        # cook still loaded (a tipped or dry sous vide reports itself active), and
        # either carries on or is seen stopped. Until then the cook stays open,
        # so a cook interrupted by an error and then by lost contact still counts
        # as open (cook_open), and its settings are not offered as the next cook's.
        interrupted = not before.online or before.state is CookState.ERROR
        # The id names the cook, and changing a running cook keeps it. A different
        # one is another cook, begun while the live connection was down (the last
        # report stays as it was then), so nothing saw the first one end. A cook
        # waiting for Start on the oven has no id yet: it gets one as it begins.
        if before.active and status.active and open_cook and status.cook_id and (
            appliance.last_cook_id is None or before.state is CookState.WAITING_FOR_BUTTON
        ):
            appliance.last_cook_id = status.cook_id
        another = bool(status.cook_id) and status.cook_id != appliance.last_cook_id
        if status.active and (not before.active or another):
            if not (open_cook and interrupted and status.cook_id == appliance.last_cook_id):
                # Not the cook that was running when contact went: a new one. (The
                # same one carries on, with its preset.)
                # Only a start sent moments ago: one the appliance never began
                # must not label a cook someone starts by hand later.
                pending = self._pending_start.pop(appliance.serial, None)
                appliance.last_cook = {
                    "started_at": now.isoformat(timespec="seconds"),
                    "ended_at": None,
                    "settings_from": pending[0]
                    if pending is not None and now - pending[1] <= START_WAIT
                    else STARTED_ELSEWHERE,
                }
                appliance.last_cook_id = status.cook_id
                _LOGGER.info("A cook started on the %s", product)
        elif (
            status.online
            and not status.active
            and status.state is not CookState.ERROR
            and open_cook
            and (before.active or interrupted)
        ):
            # Seen stopped, or back in contact with the cook over (losing contact is
            # not the cook ending, so the last cook kept its finish time till now).
            cook["ended_at"] = now.isoformat(timespec="seconds")
            _LOGGER.info("The cook on the %s stopped", product)
        if status.online and status.active and appliance.last_cook is not None:
            # In contact during the cook: the live entities show its finish, and
            # what it is set to is kept (the first report can leave it out).
            appliance.last_cook.pop("finish_at", None)
            if status.target_temp_c is not None:
                appliance.last_cook["target_temperature_c"] = status.target_temp_c
            if status.cook_time_s:
                appliance.last_cook["duration_s"] = status.cook_time_s
        self._remember(appliance)

    @callback
    def _hold_finish(self, appliance: Appliance, seen: ApplianceStatus) -> None:
        """Contact is lost during a cook: keep when it was due to finish.

        The cook's end and time remaining go unavailable with the appliance, so
        the last cook carries the finish time last seen until the cook is seen to end.
        """
        cook = appliance.last_cook
        if cook is None or cook.get("ended_at") or seen.ends_at is None:
            return
        cook["finish_at"] = seen.ends_at.isoformat(timespec="seconds")
        self._remember(appliance)

    @callback
    def _handle_message(self, msg: Any) -> None:
        # Keep every message for the appliance, even ones that are ignored or
        # out of date: the sequence is what diagnostics are for.
        serial = msg.get("serialNumber") if isinstance(msg, dict) else None
        if (logged := self.appliances.get(serial)) is not None:
            logged.messages.append(
                {"at": dt_util.utcnow().isoformat(timespec="seconds"), "message": msg}
            )
        update = parse_message(msg)
        if update is None or (appliance := self.appliances.get(update.serial)) is None:
            return
        if not self._tracker.apply(update, appliance.model):
            return
        appliance.state = self._tracker.state(update.serial)
        firmware = appliance.status.firmware
        before = appliance.status
        appliance.status = parse_status(appliance.model, appliance.state, previous=appliance.status)
        self._track(appliance, before)
        if appliance.status.firmware and appliance.status.firmware != firmware:
            self._update_sw_version(appliance)
        self.async_update_listeners()

    @callback
    def _update_sw_version(self, appliance: Appliance) -> None:
        if device := device_for(self.hass, appliance.serial):
            dr.async_get(self.hass).async_update_device(
                device.id, sw_version=appliance.status.firmware
            )

    # -- commands --------------------------------------------------------------

    def control_allowed(self, appliance: Appliance) -> bool:
        """Whether cooks may be started or changed (stopping always is)."""
        return MODELS[appliance.model].tested or bool(
            self.config_entry.options.get(CONF_ALLOW_UNTESTED_CONTROL)
        )

    def _ensure_control_allowed(self, appliance: Appliance) -> None:
        if not self.control_allowed(appliance):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="untested_control",
                translation_placeholders={"product": MODELS[appliance.model].product},
            )

    def ensure_seen(self, appliance: Appliance) -> None:
        """Refuse a command while the live connection is being opened again, before
        anything is sent: the appliance may be doing something else by now, and
        nobody could see what came of it. Never asked for a stop."""
        if self.renewing:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="connection_renewing",
                translation_placeholders={"appliance": self.spoken_name(appliance)},
            )

    def ensure_can_start(self, appliance: Appliance) -> None:
        """Refuse a start nothing would come of or be seen, or one over a cook an
        error stopped, before anything is sent."""
        if (report := self.offline_report(appliance)) is not None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="cannot_start_offline",
                translation_placeholders={
                    "appliance": self.spoken_name(appliance),
                    "reason": f"{report['text']} {report['to_try']}",
                },
            )
        self.ensure_seen(appliance)
        if appliance.status.cook_loaded:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="already_cooking",
                translation_placeholders={"appliance": self.spoken_name(appliance)},
            )

    def spoken_name(self, appliance: Appliance) -> str:
        """What a person calls it: their device name, the app's name, or the product."""
        from .services import appliance_name

        return appliance_name(self.hass, appliance)

    async def async_start_cook(
        self,
        appliance: Appliance,
        settings: CookSettings | None = None,
        source: str | None = None,
    ) -> None:
        """Start a cook; `source` says where its settings came from (the next
        cook's settings when none is given), for the last cook to repeat."""
        self._ensure_control_allowed(appliance)
        self.ensure_can_start(appliance)
        try:
            steps = build_manual_steps(appliance.model, settings or appliance.settings)
        except ValueError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="start_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._pending_start[appliance.serial] = (
            source or self.settings_source(appliance), dt_util.utcnow()
        )
        try:
            await self._call(
                self.client.load_manual_recipe(
                    appliance.serial,
                    appliance.model,
                    firmware_for(appliance.model, appliance.state),
                    steps,
                    locale=self._locale(),
                )
            )
        except Exception:
            self._pending_start.pop(appliance.serial, None)
            raise

    @callback
    def note_settings_preset(self, appliance: Appliance, name: str) -> None:
        """The panel filled the cook settings from this preset."""
        appliance.settings_preset = (name, replace(appliance.settings))

    @callback
    def apply_preset(self, appliance: Appliance, preset: Preset) -> None:
        """Fill in the next cook's settings from a preset; nothing starts.

        The panel's preset list and the Preset select both come here. Raises
        PresetError when the preset does not fit the appliance.
        """
        fahrenheit = self.hass.config.units.temperature_unit == UnitOfTemperature.FAHRENHEIT
        appliance.settings = applied_settings(
            preset, appliance.model, appliance.settings, fahrenheit=fahrenheit
        )
        self.note_settings_preset(appliance, preset.spoken_name)
        self.keep_settings(appliance)
        # The setting entities show the new settings.
        self.async_update_listeners()

    async def async_stop_cook(self, appliance: Appliance) -> None:
        await self._call(
            self.client.stop_recipe(
                appliance.serial,
                appliance.model,
                firmware=firmware_for(appliance.model, appliance.state),
                reason=StopRecipeReason.CANCEL,
            )
        )

    async def async_finish_wait(self, appliance: Appliance) -> None:
        """The app's on-screen button: food in, or food out."""
        self._ensure_control_allowed(appliance)
        self.ensure_seen(appliance)
        if appliance.model in FINISH_WAIT_MODELS:
            await self._call(
                self.client.finish_wait(
                    appliance.serial,
                    appliance.model,
                    build_finish_wait(appliance.model, appliance.state),
                )
            )
            return
        try:
            step = build_next_step(appliance.state)
        except ValueError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="edit_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        await self._call(
            self.client.send_step(
                appliance.serial,
                appliance.model,
                firmware_for(appliance.model, appliance.state),
                step.recipe_id,
                step.step_index,
            )
        )

    async def async_edit_cook(
        self,
        appliance: Appliance,
        *,
        temperature_c: float | None = None,
        duration_s: int | None = None,
    ) -> None:
        self._ensure_control_allowed(appliance)
        self.ensure_seen(appliance)
        if not MODELS[appliance.model].can_edit_cook:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="stop_cook_first"
            )
        try:
            edit = build_edit(
                appliance.model, appliance.state, appliance.status,
                temperature_c=temperature_c, duration_s=duration_s,
            )
        except ValueError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="edit_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        if edit.csj_program is not None:
            await self._call(
                self.client.csj_update_program(appliance.serial, edit.csj_program)
            )
        else:
            await self._call(
                self.client.update_cook(
                    appliance.serial, appliance.model, edit.updates,
                    uuid=edit.uuid, step=edit.step,
                )
            )

    async def _call(self, request: Awaitable[_T]) -> _T:
        try:
            result = await request
        except BrevilleAuthError as err:
            self._set_auth_failed(True)
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_expired"
            ) from err
        except (BrevilleError, aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="request_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._set_auth_failed(False)
        return result

    def _locale(self) -> str:
        language = self.hass.config.language or "en"
        if "-" in language:
            return language
        country = self.hass.config.country
        return f"{language}-{country}" if country else "en-US"
