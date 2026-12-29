"""Is any app running away?

On when an app has stayed above the add-on's runaway threshold for the
runaway time. It never goes unavailable — Home Assistant hides an
unavailable entity's attributes, and the reason would go with them — and it
is UNKNOWN, not off, when the add-on has stopped measuring: "I could not
look" is not "nothing is running hot".

"Running hot" is either the add-on's threshold, a share of the WHOLE machine,
or one CPU core held busy (on an 8-core machine a stuck single-threaded loop
is only 12.5% of the whole and could never reach the threshold); each app's
`reason` says which, and how far it went. `rule` says what counts (every
reading, not an average), and `not_counted` names each app whose average is
over the limit without counting, and why. `last_episode` is the last app that
ran away (peak, start, end), or `none_since` says since when nothing has.
`recent_episodes` lists the newest of the last week, and `episodes_by_app`
counts all of that week's for each app, from `episodes_since` on, one for each
time this sensor turned on (`episodes_note` says what is left out, and so does
the `reason` of a listed one that began earlier); one still going has no end yet. `checked_at` is when the add-on last looked. It is
written to history when an episode starts or ends, and otherwise only every
few minutes to move `checked_at` and `not_counted` on; the lists and the
moving times are kept out of the recorder.

An automation acting on it restarts with Home Assistant's own action:

    action: hassio.addon_restart
    data:
      addon: "{{ state_attr('binary_sensor.bruh_task_manager_runaway_app', 'apps')[0].slug }}"
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TaskManagerEntity

# With nothing else changed, `checked_at` is moved on this often.
REFRESH_S = 300.0


def _when(epoch):
    if not isinstance(epoch, (int, float)):
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="seconds")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    add_entities([RunawayBinarySensor(coordinator, entry, "runaway_app")])


def _episode(row: dict, whole: str) -> dict:
    return {"app": row.get("name"), "slug": row.get("slug"),
            "peak_percent": row.get("peak"), "percent_of": whole,
            "start": _when(row.get("start")), "end": _when(row.get("end")),
            "reason": row.get("reason")}


def _rows(runaway: dict, field: str) -> list[dict]:
    return [r for r in runaway.get(field) or [] if isinstance(r, dict)]


def _signature(data: dict):
    """What a write is owed for: everything but the moving figures."""
    runaway = data.get("runaway") or {}
    return (bool(data.get("available")), data.get("reason"),
            tuple((a.get("key"), a.get("why")) for a in _rows(runaway, "apps")),
            tuple((r.get("name"), r.get("start"), r.get("end"))
                  for r in _rows(runaway, "recent")),
            repr(runaway.get("last")), runaway.get("threshold"), runaway.get("minutes"))


class RunawayBinarySensor(TaskManagerEntity, BinarySensorEntity):
    _attr_name = "Runaway app"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _unrecorded_attributes = frozenset({"checked_at", "not_counted", "recent_episodes",
                                        "episodes_by_app", "episodes_since", "episodes_note"})

    def __init__(self, coordinator, entry, key: str) -> None:
        super().__init__(coordinator, entry, key)
        self._shown: dict = self.data
        self._sig = _signature(self._shown)
        self._at = time.monotonic()

    @callback
    def _handle_coordinator_update(self) -> None:
        sig = _signature(self.data)
        now = time.monotonic()
        if sig != self._sig or now - self._at >= REFRESH_S:
            self._shown, self._sig, self._at = self.data, sig, now
            self.async_write_ha_state()

    @property
    def is_on(self):
        if not self._shown.get("available"):
            return None
        return bool((self._shown.get("runaway") or {}).get("apps"))

    @property
    def extra_state_attributes(self) -> dict:
        data = self._shown
        runaway = data.get("runaway") or {}
        apps = _rows(runaway, "apps")
        cpus = runaway.get("cpus")
        # What every percentage here is a share of.
        whole = f"the whole machine ({cpus} CPU cores)" if cpus else "the whole machine"
        last = runaway.get("last") if isinstance(runaway.get("last"), dict) else None
        if not data.get("available"):
            reason = data.get("reason")
        elif apps:
            reason = " ".join(f"{a.get('name')}: {a.get('reason')}" for a in apps
                              if a.get("reason"))
        else:
            reason = ""
        out = {
            "apps": [{"name": a.get("name"), "slug": a.get("slug"),
                      "cpu_percent": a.get("cpu"), "peak_percent": a.get("peak"),
                      "percent_of": whole, "minutes": a.get("minutes"), "reason": a.get("reason")}
                     for a in apps],
            "threshold_percent": runaway.get("threshold"),
            "threshold_of": whole,
            "one_core_percent": runaway.get("one_core_percent"),
            "minutes": runaway.get("minutes"),
            "rule": runaway.get("rule"),
            "not_counted": [{"name": a.get("name"), "slug": a.get("slug"),
                             "average_percent": a.get("average"), "percent_of": whole,
                             "last_below": _when(a.get("last_below")),
                             "reason": a.get("reason")}
                            for a in _rows(runaway, "not_counted")],
            "reason": reason,
            "checked_at": _when(runaway.get("checked_at")),
        }
        if last:
            out["last_episode"] = _episode(last, whole)
        else:
            out["last_episode"] = None
            out["none_since"] = _when(runaway.get("watching_since"))
        if "recent" in runaway:  # not in the file of an older add-on
            out["recent_episodes"] = [_episode(r, whole) for r in _rows(runaway, "recent")]
            out["episodes_by_app"] = [
                {"app": a.get("name"), "slug": a.get("slug"), "episodes": a.get("episodes")}
                for a in _rows(runaway, "by_app")]
            out["episodes_since"] = _when(runaway.get("recent_since"))
            out["episodes_note"] = runaway.get("counts_note")
        return out
