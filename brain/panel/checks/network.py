"""Network health — Wi-Fi (UniFi), the Z-Wave mesh and the Zigbee mesh.

A device that keeps dropping off is the commonest complaint about a smart
home and the one Home Assistant explains least: an entity goes
`unavailable`, comes back, goes again, and nothing anywhere says whether
it was the device, the radio it talks through or the integration. Each of
the three networks a house runs keeps its own record of the answer, and
none of it reaches a state:

* **Wi-Fi.** The UniFi integration publishes a tracker per client saying
  which access point and radio it is associated with. A device whose
  tracker says it is connected while its own entities (another
  integration on the same device, joined through the device registry's
  MAC connection) have been unavailable for hours is a *hung association*
  — the radio holds the client and the client has stopped talking — and
  when several hang on one access point it is the access point, so they
  are one row naming it. A device that went unavailable many separate
  times in a week while UniFi never saw it leave is *flapping*.
* **Z-Wave.** `last_changed` resets at every restart, which is how a dead
  battery node stayed hidden for a year. Z-Wave JS keeps its own "last
  seen" per node (`zwave_js/node_statistics`), and the node's status says
  whether it sleeps on a battery; a battery node silent past three of its
  wake-up intervals (or a day and a bit when the interval is unknown) has
  dropped off. The same statistics carry the link's signal and
  round-trip time.
* **Zigbee.** ZHA records `last_seen`, link quality and the power source
  per device (`zha/devices`, already read for `dev.zha_unseen`).

**What is not a device dropping is said apart, or not at all.** A minute
in which Home Assistant restarted, or in which every UniFi tracker went
unavailable together, is the house or the integration; it is never
counted as a device's drop, and the second happening repeatedly is a
sentence of its own on the card.

**Every device dropping off Wi-Fi is ONE card** (`connectivity`, check
`net.connectivity`), hung or flapping, and every silent Z-Wave or Zigbee
device one other (`silent`, `net.silent`), each kept up to date in place.
The per-device checks they replaced (`REPLACED`, `SILENT_REPLACED`) file
nothing. One device is reported by one check: a hung association
is this module's, not `dev.unavailable`'s (which asks
:func:`wifi_hung_devices`), and a quiet Zigbee device is either
`net.silent`'s (hours) or `dev.zha_unseen`'s (a week), decided by
one classifier (:func:`zigbee_quiet`) — `dev.unavailable` and
`dev.zwave_dead`'s arrangement.
"""
from __future__ import annotations

import re

import left_out
import textclip
from numfmt import count, span as _numfmt_span

from . import _trigger_words
from ._registry_facts import SELF_PLATFORMS, entry_not_loaded, is_node_status
from ._util import (DAY, RESTART_WINDOW_S, SOFTWARE_DOMAINS, CouldNotLook,
                    House, after_restart, domain_of, ha_starts, num,
                    without_mac, parse_ts, when)

# The integration whose trackers are the Wi-Fi clients.
UNIFI_PLATFORMS = frozenset({"unifi"})
# What the UniFi integration calls each radio.
RADIO_BANDS = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}
# A device whose own entities have all been unavailable this long while its
# tracker says it is connected is hung. Two hours rather than minutes: an
# integration that polls slowly, or a device rebooting after an update,
# is unavailable for a while with nothing wrong.
HUNG_MIN_S = 2 * 3600
# An integration with at least this many devices, every one of them down
# and spread over more than one access point, is the integration rather
# than the Wi-Fi — `sys.entry_failed` and the log say why.
OUTAGE_MIN_DEVICES = 3
# How much Wi-Fi history a checks pass fetches, and for how many clients:
# bounded the way the appliance and job fetches are.
FLAP_DAYS = 7
FLAP_FETCH_MAX = 30
# A device that went unavailable at least this many separate times in the
# window, with its tracker never leaving, is flapping.
FLAP_MIN_SPELLS = 10
# Changes this close together across this many entities are one event (a
# restart, an integration losing its server), never a device's own drop.
MASS_WINDOW_S = 90
MASS_MIN = 3
# Every UniFi tracker going down together this many times in the window is
# the integration's own row.
UNIFI_DROPS_MIN = 3
UNIFI_DROP_SHARE = 0.8
# Rows a check files at most; past it the rest go on the decision trail.
MAX_ROWS = 6

# The domains a probe entity is chosen from, best first: a switch or a
# light changes when somebody uses it, a sensor may change every few
# seconds and would make the history fetch a week of readings.
PROBE_DOMAINS = ("switch", "light", "binary_sensor", "lock", "cover", "fan",
                 "climate", "media_player", "valve", "siren", "vacuum",
                 "humidifier", "water_heater", "sensor")

# A label a person puts on a device they are not using. Matched as whole
# words against the label's name (and its id, which is the name slugified,
# for a label registry that could not be read).
NOT_IN_USE_PHRASES = ("not in use", "not used", "unused", "spare", "storage",
                      "stored", "inactive", "retired", "decommissioned",
                      "disabled", "offline")

# Z-Wave JS's node status (`NodeStatus`, an int over the WebSocket, a word
# on some payloads).
ZWAVE_STATUS = {0: "unknown", 1: "asleep", 2: "awake", 3: "dead", 4: "alive"}
ZWAVE_BATTERY_STATUSES = frozenset({"asleep", "awake"})
# A battery node checks in at least this often when its wake-up interval
# is unknown.
ZWAVE_SILENT_FALLBACK_S = 26 * 3600
# Three missed check-ins, never fewer than this however short the interval.
ZWAVE_MISSED_WAKEUPS = 3
ZWAVE_SILENT_FLOOR_S = 2 * 3600
# A link this weak or this slow is worth moving something for.
ZWAVE_RSSI_WEAK = -90
ZWAVE_RTT_SLOW_MS = 150
# Fewer commands than this since the statistics last reset and the signal
# and round trip are a handful of samples, not a link.
ZWAVE_MIN_COMMANDS = 5

# Zigbee: a router under this link quality weakens everything behind it.
ZIGBEE_WEAK_LQI = 40
# A weak router is only worth a card if it has also dropped out lately: the
# window its availability is read over, and how many routers are asked about.
ZIGBEE_DROPOUT_HOURS = 48
ZIGBEE_FETCH_MAX = 30
ZIGBEE_MAINS_QUIET_S = 6 * 3600
ZIGBEE_BATTERY_QUIET_S = 26 * 3600
# A device quieter than this has dropped off the mesh: `dev.zha_unseen`'s.
# Sleepy sensors check in daily at the very least; a week is not a sleep.
ZIGBEE_DROPPED_DAYS = 7


# ---------------------------------------------------------------------------
# shared
# ---------------------------------------------------------------------------

def _named(name: str, fallback: str) -> str:
    """A name with any hardware address taken out; the fallback when the
    name WAS the address (UniFi names a client with no host name by it)."""
    return without_mac(name) or fallback


def _self_platforms() -> frozenset:
    return SELF_PLATFORMS


def _phrase_words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip() + " "


def _label_names(house: House, ids) -> list[str]:
    known = {}
    for row in house.snap.get("labels") or []:
        if isinstance(row, dict) and row.get("label_id"):
            known[str(row["label_id"])] = str(row.get("name") or "")
    out = []
    for label in ids or ():
        out.append(str(label))
        if known.get(str(label)):
            out.append(known[str(label)])
    return out


def not_in_use(house: House, device: dict | None, entity_id: str = "") -> bool:
    """A device somebody disabled, or labelled as not in use.

    Asked by every check here: a spare plug in a drawer and a sensor taken
    down for the summer go quiet because they are meant to, and a card
    about one is a card about a decision somebody already made.
    """
    labels: list = []
    if device:
        if device.get("disabled_by"):
            return True
        labels += list(device.get("labels") or ())
    reg = house.registry.get(entity_id) or {} if entity_id else {}
    if reg.get("disabled_by"):
        return True
    labels += list(reg.get("labels") or ())
    for name in _label_names(house, labels):
        words = _phrase_words(name)
        if any(f" {p} " in words for p in NOT_IN_USE_PHRASES):
            return True
    # Or the household said so on a card: finished with, broken, or Stop
    # watching, about any entity of the device (`House.settled_device`).
    return bool(house.settled_device(device, entity_id))


def _device_entities(house: House, device_id: str) -> list[str]:
    return sorted(str(r["entity_id"]) for r in house.entities
                  if r.get("device_id") == device_id and r.get("entity_id"))


def _report_entity(house: House, device_id: str) -> str:
    """The entity a device's row is filed under: its first enabled one."""
    for eid in _device_entities(house, device_id):
        if house.enabled(eid):
            return eid
    return ""


# ---------------------------------------------------------------------------
# Wi-Fi (UniFi)
# ---------------------------------------------------------------------------

def norm_mac(value) -> str:
    return str(value or "").strip().lower().replace("-", ":")


def _mac_index(house: House) -> dict[str, list[str]]:
    """MAC → the device ids whose registry connections carry it."""
    out: dict[str, list[str]] = {}
    for dev_id, dev in house.devices.items():
        for conn in dev.get("connections") or ():
            if (isinstance(conn, (list, tuple)) and len(conn) == 2
                    and str(conn[0]).lower() == "mac"):
                out.setdefault(norm_mac(conn[1]), []).append(dev_id)
    return out


def device_keys(snap) -> dict[str, str]:
    """``{entity id: device id}`` for every entity that is on a device —
    the device a finding about it is ABOUT (#440).

    The registry's own device for most entities. A Wi-Fi client UniFi
    tracks is the exception: its tracker is joined to the device it is a
    client OF through the registry's MAC connection (`unifi_clients`' own
    join), and that device — the plug, the camera — is the key, so a drop
    filed on the plug's switch and one filed on its tracker are one
    device's. Where the MAC names several devices, the one carrying an
    entity of another integration than UniFi is the device itself. Pure
    over the snapshot, so the panel and the tests read one answer.
    """
    house = snap if isinstance(snap, House) else House(snap)
    out: dict[str, str] = {}
    for row in house.entities:
        if row.get("entity_id") and row.get("device_id"):
            out[str(row["entity_id"])] = str(row["device_id"])
    index = _mac_index(house)
    real: dict[str, bool] = {}
    for row in house.entities:
        if row.get("device_id") and row.get("platform") not in UNIFI_PLATFORMS:
            real[str(row["device_id"])] = True
    for eid in sorted(house.states):
        if domain_of(eid) != "device_tracker":
            continue
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        if not attrs.get("mac"):
            continue
        devs = sorted(index.get(norm_mac(attrs.get("mac")), ()))
        if not devs:
            continue
        own = [d for d in devs if real.get(d)]
        out[eid] = (own or devs)[0]
    return out


def ap_name(house: House, ap_mac: str) -> tuple[str, str]:
    """(name, entity id to file under) of the access point with this MAC."""
    mac = norm_mac(ap_mac)
    for dev_id in _mac_index(house).get(mac, ()):
        dev = house.devices[dev_id]
        return (_named(house.device_name(dev), "one access point"),
                _report_entity(house, dev_id))
    for eid, st in house.states.items():
        attrs = st.get("attributes") or {}
        if norm_mac(attrs.get("mac")) == mac and not attrs.get("ap_mac"):
            return _named(house.label(eid), "one access point"), eid
    return "one access point", ""


def own_entities(house: House, devices) -> list[str]:
    """What these devices report by themselves: never UniFi's or brAIn's, a
    disabled or hidden entity, or one off a settings page."""
    skip = UNIFI_PLATFORMS | _self_platforms()
    return [str(row["entity_id"]) for row in house.entities
            if row.get("device_id") in devices and row.get("entity_id")
            and row.get("platform") not in skip
            and not row.get("disabled_by") and row.get("hidden_by") != "user"
            and str(row.get("entity_category") or "") not in ("diagnostic", "config")
            and domain_of(str(row["entity_id"])) not in SOFTWARE_DOMAINS
            and row["entity_id"] in house.states]


def unifi_clients(house: House) -> list[dict]:
    """Every wireless client the UniFi integration tracks, with the devices
    its MAC joins it to and their own entities (never UniFi's)."""
    index = _mac_index(house)
    out = []
    for eid in sorted(house.states):
        if domain_of(eid) != "device_tracker":
            continue
        reg = house.registry.get(eid) or {}
        if reg.get("platform") not in UNIFI_PLATFORMS or not house.enabled(eid):
            continue
        st = house.states.get(eid) or {}
        attrs = st.get("attributes") or {}
        # A client is associated with an access point; the access points
        # and switches UniFi also tracks carry no `ap_mac`.
        if not attrs.get("ap_mac") or attrs.get("is_wired") is True:
            continue
        devices = set(index.get(norm_mac(attrs.get("mac")), ()))
        if reg.get("device_id"):
            devices.add(str(reg["device_id"]))
        own = own_entities(house, devices)
        if not own:
            continue
        devs = [house.devices[d] for d in sorted(devices) if d in house.devices]
        if any(not_in_use(house, d) for d in devs):
            continue
        out.append({"tracker": eid, "home": st.get("state") == "home",
                    "ap_mac": norm_mac(attrs.get("ap_mac")),
                    "band": RADIO_BANDS.get(str(attrs.get("radio") or "")),
                    "devices": sorted(devices), "own": sorted(own),
                    "name": _named(house.device_name(devs[0]) if devs
                                   else house.label(eid),
                                   "A device with no name")})
    return out


def _probe(house: House, own: list[str]) -> str:
    """The one entity a client's history is fetched for (`PROBE_DOMAINS`)."""
    rank = {d: i for i, d in enumerate(PROBE_DOMAINS)}
    ranked = sorted((rank.get(domain_of(e), len(rank)), e) for e in own)
    return ranked[0][1] if ranked and ranked[0][0] < len(rank) else ""


def wifi_history_candidates(snap: dict) -> list[dict]:
    """The clients whose week the checks pass fetches: a tracker and one
    probe entity each, at most `FLAP_FETCH_MAX`. Shared by the collector
    and the checks so they agree on what was asked."""
    house = House(snap)
    out = []
    for client in unifi_clients(house):
        probe = _probe(house, client["own"])
        if probe:
            out.append({**client, "probe": probe})
    return out[:FLAP_FETCH_MAX]


def _entry_down(house: House, eid: str) -> bool:
    return entry_not_loaded(house.snap, house.registry.get(eid) or {})


def _hung_clients(house: House, now: float) -> list[dict]:
    candidates = []
    for client in unifi_clients(house):
        if not client["home"]:
            continue
        own = client["own"]
        states = [house.states.get(e) or {} for e in own]
        if any(s.get("state") != "unavailable" for s in states):
            continue
        # The integration did not set up: `sys.entry_failed`'s row.
        if any(_entry_down(house, e) for e in own):
            continue
        downs = [parse_ts(s.get("last_changed")) for s in states]
        if any(t is None for t in downs):
            continue
        since = max(downs)
        if now - since < HUNG_MIN_S:
            continue
        candidates.append({**client, "since": min(downs)})
    # An integration whose every device is down, across more than one
    # access point, is the integration rather than the radio.
    by_platform: dict[str, set] = {}
    for row in house.entities:
        if row.get("device_id") and row.get("platform"):
            by_platform.setdefault(str(row["platform"]), set()).add(
                row["device_id"])
    hung_devices = {d for c in candidates for d in c["devices"]}
    out = []
    for c in candidates:
        platforms = {str((house.registry.get(e) or {}).get("platform") or "")
                     for e in c["own"]}
        outage = False
        for p in platforms:
            devs = by_platform.get(p, set())
            if len(devs) >= OUTAGE_MIN_DEVICES and devs <= hung_devices:
                aps = {x["ap_mac"] for x in candidates
                       if set(x["devices"]) & devs}
                if len(aps) > 1:
                    outage = True
        if not outage:
            out.append(c)
    return out


def wifi_hung_devices(snap: dict, now: float) -> set[str]:
    """Device ids a hung association claims — `dev.unavailable` stands
    down for them, so one box is never two rows under two fixes."""
    house = snap if isinstance(snap, House) else House(snap)
    return {d for c in _hung_clients(house, now) for d in c["devices"]}


def _rows(history: dict, eid: str) -> list[tuple[float, str]]:
    out = []
    for row in history.get(eid) or ():
        if not isinstance(row, dict):
            continue
        ts = parse_ts(row.get("last_changed") or row.get("lc")
                      or row.get("last_updated"))
        if ts is not None:
            out.append((ts, str(row.get("state") if "state" in row
                                else row.get("s"))))
    return sorted(out)


def _went_down(rows: list[tuple[float, str]]) -> list[float]:
    """The moments a series went INTO unavailable from something else."""
    out, prev = [], None
    for ts, state in rows:
        if state == "unavailable" and prev not in (None, "unavailable"):
            out.append(ts)
        prev = state
    return out


def _mass_moments(drops: dict[str, list[float]], minimum: int) -> list[float]:
    """The moments at least `minimum` of these series went down together."""
    events = sorted((t, e) for e, ts in drops.items() for t in ts)
    out: list[float] = []
    for i, (t, _e) in enumerate(events):
        near = {e for tt, e in events[i:] if tt - t <= MASS_WINDOW_S}
        if len(near) >= minimum and (not out or t - out[-1] > MASS_WINDOW_S):
            out.append(t)
    return out


def _near(t: float, moments: list[float], before: float = MASS_WINDOW_S,
          after: float = MASS_WINDOW_S) -> bool:
    return any(-before <= t - m <= after for m in moments)


def _wifi_week(snap: dict) -> tuple[dict, list[dict], dict, dict]:
    hist = (snap.get("wifi_history") or {}).get("entities") or {}
    cands = [c for c in wifi_history_candidates(snap)
             if c["probe"] in hist and c["tracker"] in hist]
    probe_drops = {c["probe"]: _went_down(_rows(hist, c["probe"]))
                   for c in cands}
    tracker_drops = {c["tracker"]: _went_down(_rows(hist, c["tracker"]))
                     for c in cands}
    return hist, cands, probe_drops, tracker_drops


def _unifi_moments(tracker_drops: dict) -> list[float]:
    n = len(tracker_drops)
    if n < MASS_MIN:
        return []
    return _mass_moments(tracker_drops, max(MASS_MIN,
                                            int(n * UNIFI_DROP_SHARE + 0.999)))


# ---------------------------------------------------------------------------
# Z-Wave
# ---------------------------------------------------------------------------

def zwave_status(node: dict) -> str:
    raw = (node.get("status") or {}).get("status") if isinstance(
        node.get("status"), dict) else None
    if isinstance(raw, bool):
        return "unknown"
    if isinstance(raw, int):
        return ZWAVE_STATUS.get(raw, "unknown")
    return str(raw or "unknown").lower()


def _device_has_battery(house: House, device_id: str) -> bool:
    for eid in _device_entities(house, device_id):
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        if attrs.get("device_class") == "battery":
            return True
    return False


def _zwave_entity_value(house: House, device_id: str, *names: str):
    """The state of a Z-Wave JS entity on this device named by its
    translation key or the end of its unique id."""
    for eid in _device_entities(house, device_id):
        reg = house.registry.get(eid) or {}
        if reg.get("platform") != "zwave_js":
            continue
        uid = str(reg.get("unique_id") or "")
        key = str(reg.get("translation_key") or "")
        if any(key == n or uid.endswith("." + n) or uid.endswith("-" + n)
               for n in names):
            st = (house.states.get(eid) or {}).get("state")
            if st not in (None, "unknown", "unavailable"):
                return st
    return None


def wake_interval_s(house: House, device_id: str, node: dict) -> float | None:
    """The node's wake-up interval in seconds, where anything says it."""
    for part in (node.get("status"), node.get("statistics")):
        if isinstance(part, dict):
            v = num(part.get("wake_up_interval") or part.get("wakeUpInterval"))
            if v and v > 0:
                return v
    v = num(_zwave_entity_value(house, device_id, "wake_up_interval",
                                "wakeUpInterval", "132-0-wakeUpInterval"))
    return v if v and v > 0 else None


def zwave_last_seen(house: House, device_id: str, node: dict) -> float | None:
    """When Z-Wave JS last heard from the node — its own record, which a
    restart does not reset. Never `last_changed`."""
    stats = node.get("statistics") if isinstance(node.get("statistics"), dict) else {}
    ts = parse_ts(stats.get("last_seen") or stats.get("lastSeen"))
    if ts is not None:
        return ts
    return parse_ts(_zwave_entity_value(house, device_id, "last_seen"))


def _zwave_limit(house: House, device_id: str, node: dict) -> tuple:
    """(how long a battery node may say nothing, its wake-up interval), or
    (None, None) for one on the mains, which may be quiet in good order."""
    status = zwave_status(node)
    if status not in ZWAVE_BATTERY_STATUSES and not (
            status in ("unknown", "dead") and _device_has_battery(house, device_id)):
        return None, None
    interval = wake_interval_s(house, device_id, node)
    return (max(ZWAVE_MISSED_WAKEUPS * interval, ZWAVE_SILENT_FLOOR_S)
            if interval else ZWAVE_SILENT_FALLBACK_S), interval


def _zwave_nodes(house: House):
    for dev_id, node in sorted((house.snap.get("zwave_nodes") or {}).items()):
        if not isinstance(node, dict):
            continue
        dev = house.devices.get(dev_id)
        if not dev or not_in_use(house, dev):
            continue
        status = node.get("status") if isinstance(node.get("status"), dict) else {}
        if status.get("is_controller_node"):
            continue
        entity = ""
        for eid in _device_entities(house, dev_id):
            if is_node_status(eid, house.registry.get(eid) or {}):
                entity = eid
                break
        entity = entity or _report_entity(house, dev_id)
        if entity and not_in_use(house, dev, entity):
            continue
        yield dev_id, dev, node, entity


def _silent_nodes(house: House, now: float) -> list[dict]:
    out = []
    for dev_id, dev, node, entity in _zwave_nodes(house):
        if zwave_status(node) == "dead":
            continue                     # `dev.zwave_dead`'s
        limit, interval = _zwave_limit(house, dev_id, node)
        if limit is None:
            continue
        seen = zwave_last_seen(house, dev_id, node)
        if seen is None:
            continue                     # could not tell — never last_changed
        if now - seen < limit:
            continue
        out.append({"device_id": dev_id,
                    "name": _named(house.device_name(dev), "A Z-Wave device"),
                    "entity": entity, "seen": seen, "interval": interval,
                    "limit": limit})
    return out


def zwave_silent_devices(snap, now: float) -> set[str]:
    """Device ids `net.zwave_silent` claims — `dev.battery_low` stands down
    for them: a battery a silent node last reported is not news."""
    house = snap if isinstance(snap, House) else House(snap)
    return {n["device_id"] for n in _silent_nodes(house, now)}


def _span(seconds: float) -> str:
    return _numfmt_span(seconds)


def zwave_link(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    silent = {n["device_id"] for n in _silent_nodes(house, now)}
    rows = []
    for dev_id, dev, node, entity in _zwave_nodes(house):
        if dev_id in silent or zwave_status(node) == "dead":
            continue
        stats = node.get("statistics")
        if not isinstance(stats, dict):
            continue
        sent = num(stats.get("commands_tx"))
        if sent is not None and sent < ZWAVE_MIN_COMMANDS:
            continue
        # What a weak link cost (#1865): commands Z-Wave JS dropped or that
        # got no answer. A weak signal with none lost breaks nothing.
        lost = sum(int(num(stats.get(k)) or 0) for k in
                   ("commands_dropped_tx", "commands_dropped_rx",
                    "timeout_response"))
        if lost <= 0:
            continue
        rssi = num(stats.get("rssi"))
        rtt = num(stats.get("rtt"))
        # Z-Wave JS reports 125-127 for "no reading"; a signal is negative.
        weak = rssi is not None and -128 < rssi < 0 and rssi <= ZWAVE_RSSI_WEAK
        slow = rtt is not None and rtt >= ZWAVE_RTT_SLOW_MS
        if not (weak or slow):
            continue
        if entity and not house.should_report(entity, "net.zwave_link"):
            continue
        said = []
        if weak:
            said.append(f"its signal is {rssi:g} dBm (under {ZWAVE_RSSI_WEAK} "
                        "is weak)")
        if slow:
            said.append(f"a command takes {rtt:g} ms to come back (over "
                        f"{ZWAVE_RTT_SLOW_MS} ms is slow)")
        rows.append({
            "text": f"{_named(house.device_name(dev), 'A Z-Wave device')} "
                    "has a weak Z-Wave link",
            "detail": "Z-Wave JS says " + " and ".join(said)
                      + f", and {lost} command{'' if lost == 1 else 's'} "
                      "to or from it were dropped or got no answer, so "
                      "what it is told to do does not always happen.",
            "fix": ("Move it or the controller closer, or add a plugged-in "
                    "Z-Wave device between them (a smart plug works), then "
                    "rebuild its routes from its device page."),
            "severity": "warning",
            "fixable": False,
            "entity_id": entity,
            "_order": rssi if weak else 0,
        })
    rows.sort(key=lambda r: r["_order"])
    for r in rows:
        r.pop("_order", None)
    if len(rows) > MAX_ROWS:
        house.gave_up("net.zwave_link", rows[MAX_ROWS:],
                      "more weak links than one card a node can say")
        rows = rows[:MAX_ROWS]
    return rows


# ---------------------------------------------------------------------------
# Zigbee
# ---------------------------------------------------------------------------

def _zha_mains(dev: dict) -> bool:
    power = str(dev.get("power_source") or "").lower()
    return power.startswith("mains") or str(dev.get("device_type") or "") == "Router"


def zigbee_quiet(dev: dict, now: float) -> str | None:
    """`dropped` (a week: `dev.zha_unseen`'s), `quiet` (hours, by power
    source: `net.zigbee_silent`'s) or None. One classifier, so one device
    is never both."""
    seen = parse_ts(dev.get("last_seen"))
    if seen is None:
        return None
    quiet = now - seen
    if quiet >= ZIGBEE_DROPPED_DAYS * DAY:
        return "dropped"
    return "quiet" if quiet >= _zigbee_limit(dev) else None


def _zigbee_limit(dev: dict) -> float:
    """How long a Zigbee device may say nothing, by its power source."""
    return ZIGBEE_MAINS_QUIET_S if _zha_mains(dev) else ZIGBEE_BATTERY_QUIET_S


def zigbee_devices(house: House):
    """`(zha row, registry device or None, entity to file under)` for every
    Zigbee device a check may speak about: never the coordinator, a
    disabled device or one labelled not in use."""
    for dev in house.snap.get("zha_devices") or []:
        if not isinstance(dev, dict):
            continue
        if str(dev.get("device_type") or "") == "Coordinator":
            continue
        reg_id = str(dev.get("device_reg_id") or "")
        reg = house.devices.get(reg_id)
        entity = _report_entity(house, reg_id) if reg else ""
        if not_in_use(house, reg, entity):
            continue
        yield dev, reg, entity


def zigbee_name(dev: dict, reg: dict | None, house: House) -> str:
    if reg:
        return _named(house.device_name(reg), "A Zigbee device")
    return _named(str(dev.get("user_given_name") or dev.get("name") or ""),
                  "A Zigbee device")


def zigbee_quiet_devices(snap, now: float, only: str = "") -> set[str]:
    """Registry device ids a Zigbee silence check claims (either class, or
    ``only`` the one named) — `dev.unavailable` stands down for them."""
    house = snap if isinstance(snap, House) else House(snap)
    return {str(d.get("device_reg_id")) for d, reg, _e in zigbee_devices(house)
            if reg and (zigbee_quiet(d, now) == only if only
                        else zigbee_quiet(d, now))}


def _reported_by(house: House, device_id: str, platform: str) -> list[str]:
    """What the device itself reports, not what another integration keeps
    beside it (a battery note, a helper)."""
    return [e for e in house.on_device(device_id)
            if e in house.states and house.enabled(e)
            and (house.registry.get(e) or {}).get("platform") == platform]


def last_heard(house: House, eid: str) -> float | None:
    """When the device this entity is on last said anything through its own
    integration: what any of its entities reported (a remote's press is an
    event of its own, and never moves its battery reading), or its network's
    own record of it. Not what was only written again after a restart, nor
    what another integration keeps beside it. None when nothing says."""
    from .audit import _seen  # noqa: PLC0415 — one reading of "reported"
    reg = house.registry.get(eid) or {}
    device, platform = str(reg.get("device_id") or ""), reg.get("platform")
    stamps = []
    for e in {eid, *(_reported_by(house, device, platform) if device else ())}:
        st = house.states.get(e) or {}
        if (domain_of(e) not in ("update", "button", "scene") and str(
                st.get("state") or "").lower() not in ("", "unavailable", "unknown")):
            at = _seen(st)
            if at and not after_restart(house.snap, at):
                stamps.append(at)
    node = (house.snap.get("zwave_nodes") or {}).get(device)
    if platform == "zwave_js" and isinstance(node, dict):
        stamps.append(zwave_last_seen(house, device, node))
    if platform == "zha" and device:
        stamps += [parse_ts(d.get("last_seen")) for d in house.snap.get("zha_devices") or []
                   if isinstance(d, dict) and str(d.get("device_reg_id") or "") == device]
    return max((s for s in stamps if s), default=None)


def dropped_entities(snap: dict, now: float) -> dict[str, float]:
    """``{entity_id: last heard}`` for what a device reports whose own
    network has not heard from it for a week: its state is only the last thing
    it said. For what may be said of the house, not for a card, so a device
    labelled not in use or answered on a card is here too, where
    `quiet_devices` leaves it out."""
    house = House({**snap, "_trail": []})
    week, out = ZIGBEE_DROPPED_DAYS * DAY, {}
    for dev in house.snap.get("zha_devices") or []:
        if isinstance(dev, dict) and zigbee_quiet(dev, now) == "dropped":
            out.update(dict.fromkeys(_reported_by(
                house, str(dev.get("device_reg_id") or ""), "zha"),
                parse_ts(dev.get("last_seen"))))
    for dev_id, node in (house.snap.get("zwave_nodes") or {}).items():
        if not isinstance(node, dict):
            continue
        dead = zwave_status(node) == "dead"
        limit = _zwave_limit(house, dev_id, node)[0]
        seen = zwave_last_seen(house, dev_id, node)
        if seen and (dead or limit) and now - seen >= max(week, limit or 0):
            out.update(dict.fromkeys(_reported_by(house, dev_id, "zwave_js"), seen))
    return out


def quiet_devices(snap: dict, now: float) -> list[dict]:
    """Every battery device nothing has been heard from, by the checks' own
    rules, for what is said outside a card: the morning brief's line and
    Morph's tiles.

    ``[{name, entity_id, at, since, battery, entities}]``: ``at`` is when it
    was last heard, ``since`` when that became long enough to be a silence,
    ``battery`` the type it takes or "", ``entities`` ``{entity_id: last
    heard}`` for what the device itself reports. A plugged-in Zigbee device
    is here only once it has been gone a week: one quiet for hours is still
    switched and still answers. Nor is one whose battery reading alone is
    old: the device was heard, so nothing about it has gone quiet.
    """
    from . import _batteries  # noqa: PLC0415 — each imports the other
    house = House({**snap, "_trail": []})   # the checks wrote the reasons
    found: dict[str, dict] = {}

    def add(device_id: str, name: str, entity: str, at: float, since: float,
            entities: dict) -> None:
        if device_id and entities and device_id not in found:
            found[device_id] = {
                "name": name, "entity_id": entity, "at": at, "since": since,
                "battery": _batteries.battery_type(house, device_id),
                "entities": entities}

    for n in _silent_nodes(house, now):
        add(n["device_id"], n["name"], n["entity"], n["seen"],
            n["seen"] + n["limit"],
            dict.fromkeys(_reported_by(house, n["device_id"], "zwave_js"), n["seen"]))
    for dev, reg, entity in zigbee_devices(house):
        gone = zigbee_quiet(dev, now)
        if not reg or not gone or (gone == "quiet" and _zha_mains(dev)):
            continue
        seen = parse_ts(dev.get("last_seen")) or now
        limit = ZIGBEE_DROPPED_DAYS * DAY if _zha_mains(dev) \
            else ZIGBEE_BATTERY_QUIET_S
        add(reg["id"], zigbee_name(dev, reg, house), entity, seen,
            seen + limit, dict.fromkeys(_reported_by(house, reg["id"], "zha"), seen))
    limit = _batteries.BATTERY_SILENT_DAYS * DAY
    for row in _batteries.battery_low(house.snap, now):
        at, eid = row.get("_heard"), row["entity_id"]
        dev = house.device_of(eid)
        if not at or not dev:
            continue
        platform = str((house.registry.get(eid) or {}).get("platform") or "")
        heard = {e: parse_ts((house.states.get(e) or {}).get("last_reported"))
                 for e in _reported_by(house, dev["id"], platform)}
        add(dev["id"], house.device_name(dev), eid, at, at + limit,
            {e: ts for e, ts in heard.items() if ts and now - ts >= limit})
    return sorted(found.values(), key=lambda r: r["at"])


def silent_entities(snap: dict, now: float) -> set[str]:
    """What the devices the network checks report as gone say of themselves:
    the quiet ones, a node the controller calls dead, and one a network card
    lists while this pass could not ask its network, which is no sign that it
    was heard from. For the reading checks, whose row it would be again."""
    from . import devices  # noqa: PLC0415 — devices imports this module
    house = House({**snap, "_trail": []})
    out = {e for d in quiet_devices(snap, now) for e in d["entities"]}
    gone = set(devices._zwave_dead_devices(house))  # noqa: SLF001
    nodes = snap.get("zwave_nodes") or {}
    zigbee = {str(d.get("device_reg_id") or "") for d in
              snap.get("zha_devices") or () if isinstance(d, dict)
              and parse_ts(d.get("last_seen")) is not None}
    for eid in snap.get("network_listed") or ():
        dev = str((house.device_of(str(eid)) or {}).get("id") or "")
        node = nodes.get(dev)
        if dev and dev not in zigbee and not (
                isinstance(node, dict) and zwave_last_seen(house, dev, node)):
            gone.add(dev)
    for dev in gone:
        for platform in ("zwave_js", "zha"):
            out.update(_reported_by(house, dev, platform))
    return out


def zigbee_history_candidates(snap: dict) -> list[str]:
    """The entity each plugged-in Zigbee device's availability is read off:
    what the collector fetches and `zigbee_weak` reads, so they agree."""
    house = House(snap)
    return [entity for dev, _reg, entity in zigbee_devices(house)
            if entity and _zha_mains(dev)][:ZIGBEE_FETCH_MAX]


def _dropouts(snap: dict, entity: str, now: float) -> list[float] | None:
    """When this entity went unavailable inside the window, or None when the
    recorder was not asked / would not answer (the check then goes on what
    the device reports now, as it always did)."""
    hist = snap.get("zigbee_history")
    if not isinstance(hist, dict) or entity not in (hist.get("entities") or {}):
        return None
    rows = _rows(hist["entities"], entity)
    start = now - ZIGBEE_DROPOUT_HOURS * 3600
    out = _went_down(rows)
    # Already unavailable when the window opened and back since is a drop too.
    before = [st for ts, st in rows if ts < start]
    inside = [t for t in out if t >= start]
    if before and before[-1] == "unavailable" and any(
            ts >= start and st != "unavailable" for ts, st in rows):
        inside.append(start)
    return sorted(inside)


def zigbee_weak(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    rows = []
    for dev, reg, entity in zigbee_devices(house):
        if not _zha_mains(dev) or zigbee_quiet(dev, now):
            continue
        if dev.get("available") is False:
            continue
        lqi = num(dev.get("lqi"))
        # 0 is "not measured" on most coordinators, never a link.
        if lqi is None or not 0 < lqi < ZIGBEE_WEAK_LQI:
            continue
        if entity and not house.should_report(entity, "net.zigbee_weak"):
            continue
        # A weak number is not a consequence (#1865): a router is a finding
        # only when it dropped out in the window, which is what breaks the
        # devices behind it. One that held its link, or whose history could
        # not be read, files nothing.
        drops = _dropouts(snap, entity, now) if entity else None
        if not drops:
            continue
        # The name and the entity both come from this one device record.
        name = zigbee_name(dev, reg, house)
        rows.append({
            "text": f"{name} is a Zigbee router with a weak link",
            "detail": (f"{name}'s link quality is {lqi:g} out of 255 (under "
                       f"{ZIGBEE_WEAK_LQI} is weak), and it dropped out "
                       f"{len(drops)} time{'' if len(drops) == 1 else 's'} "
                       f"in the past {ZIGBEE_DROPOUT_HOURS} hours, last "
                       f"{when(drops[-1])}. Other Zigbee devices route "
                       "through a plugged-in one, so each drop cuts off the "
                       "devices behind it too."),
            "fix": ("Move it or the coordinator closer, put the coordinator "
                    "on a USB extension cable away from USB 3 ports and the "
                    "Wi-Fi router, or add another plugged-in Zigbee device "
                    "between them."),
            "severity": "warning",
            "fixable": False,
            "entity_id": entity,
            "_lqi": lqi,
        })
    rows.sort(key=lambda r: r["_lqi"])
    for r in rows:
        r.pop("_lqi", None)
    if len(rows) > MAX_ROWS:
        house.gave_up("net.zigbee_weak", rows[MAX_ROWS:],
                      "too many weak routers at once to be the routers")
        rows = rows[:MAX_ROWS]
    return rows



# ---------------------------------------------------------------------------
# One card for every device dropping off the network
# ---------------------------------------------------------------------------
#
# A device hung on Wi-Fi, one that keeps dropping, a Z-Wave node gone
# silent and a Zigbee device gone quiet were each their own card, per
# device, and most of them were about a failure that had passed by the
# time anybody read it. They are one row now, under one stable text, so
# the store keeps it in place rather than filing it again: `add_many`
# dedupes it, `refresh_details` rewrites what it lists (`detail`, `items`,
# `fix`) as devices come and go, `items` carries the devices — a Wrong is
# an answer about each, and a device that turns up later is not swallowed
# by it (`findings_store.answered_items`) — and `clear_resolved` takes the
# row off when nothing is left. The detectors above are unchanged in what
# they count; what changed is that a device is LISTED only when it has
# been gone for hours (hung two, Zigbee six or a day, Z-Wave three
# wake-ups) or dropped again and again with the last drop recent, never a
# phone or a tracker, and never when many went at once.
#
# Two rules file such a card, never one: what Wi-Fi drops shows as
# unavailable everywhere in Home Assistant, and a silent Z-Wave or Zigbee
# sensor goes on showing its last reading, so nothing but this says a door
# or a leak sensor stopped reporting. As one rule, "stop raising these"
# pressed about a plug that keeps dropping off Wi-Fi hid the silent door
# sensor with it. Split, a mute of one is a mute of that one.

CONNECTIVITY_TEXT = "Some devices keep dropping off the network"
CONNECTIVITY = "net.connectivity"
SILENT_TEXT = "Some Z-Wave or Zigbee devices have gone silent"
SILENT = "net.silent"
# Checks removed outright, whose rows the connectivity card's pass clears
# (`checks.sources_ran`): `net.matter_empty` said Matter was set up with
# nothing paired, which breaks nothing (#1865).
RETIRED = ("net.matter_empty",)
# The per-device checks each of the two replaced. A Wrong given to one of
# them still stands down the device it was given about; their rows are
# cleared by the check that replaced them (`checks.sources_ran`).
REPLACED = ("net.wifi_hung", "net.wifi_flapping", "net.unifi_dropped")
SILENT_REPLACED = ("net.zwave_silent", "net.zigbee_silent")
# Repeated drops are listed only while the last one is this recent: a
# device that flapped last week and has held since has recovered.
RECENT_S = 3 * DAY
# Half or more of a mesh quiet at once is the coordinator or a restart,
# not the devices.
MASS_SHARE = 0.5
# A phone (or anything a person carries) leaves and comes back by design.
PHONE_PLATFORMS = frozenset({"mobile_app"})
PHONE_DOMAINS = frozenset({"device_tracker", "person"})
# How many devices the detail names before "and N more"; every one is in
# `items`, which the card's Show all lists.
DETAIL_NAMES = 4
# How long the list may be before it is cut to `DETAIL_NAMES`: what leaves
# room in the detail (`findings_store.MAX_DETAIL`) for the sentences after.
DETAIL_LIST_BUDGET = 360
# Each network's snapshot key and the platforms that say a house has it:
# a house with the integration whose source could not be read is "could
# not look", and a house without it simply has nothing there.
SOURCES = {"Wi-Fi": ("wifi_history", UNIFI_PLATFORMS),
           "Z-Wave": ("zwave_nodes", frozenset({"zwave_js"})),
           "Zigbee": ("zha_devices", frozenset({"zha"}))}


def _carried(house: House, devices, entity: str) -> bool:
    """Whether this is a phone or a tracker: something a person carries,
    which leaves and comes back by design."""
    if domain_of(entity) in PHONE_DOMAINS:
        return True
    for row in house.entities:
        if row.get("device_id") in set(devices or ()) and \
                str(row.get("platform") or "") in PHONE_PLATFORMS:
            return True
    return str((house.registry.get(entity) or {}).get("platform") or "") \
        in PHONE_PLATFORMS


_UNIFI_KEY_WORDS = "that is the UniFi integration losing its controller"


def unifi_shown(line: str) -> str:
    """The controller sentence as a card shows it (`shown_detail`): the
    stored one keeps its words, which the row's `detail` is compared by."""
    return line.replace(_UNIFI_KEY_WORDS,
                        "that is Home Assistant losing the UniFi controller")


def _counted_drops(snap: dict, now: float) -> tuple:
    """`(history, clients, {probe: its own drops}, the moments UniFi went,
    days)`: a restart, or many going at once, is nobody's drop."""
    hist, cands, probe_drops, tracker_drops = _wifi_week(snap)
    unifi = _unifi_moments(tracker_drops)
    mass = _mass_moments(probe_drops, max(MASS_MIN, (len(probe_drops) + 1) // 2))
    days = int((snap.get("wifi_history") or {}).get("days") or FLAP_DAYS)

    def counts(t: float) -> bool:
        return (now - t <= days * DAY and not _near(t, mass)
                and after_restart(snap, t) is None)
    return hist, cands, {
        probe: [t for t in drops if counts(t) and not _near(t, unifi)]
        for probe, drops in probe_drops.items()}, \
        [t for t in unifi if counts(t)], days


def own_drops(house: House, now: float) -> dict[str, list[float]]:
    """``{device id: when it dropped off this week}``, for the clients whose
    week was read."""
    _hist, cands, drops, _unifi, _days = _counted_drops(house.snap, now)
    return {d: drops[c["probe"]] for c in cands for d in c["devices"]}


def _wifi_entries(house: House, snap: dict, now: float) -> tuple[list, list, str]:
    """`(devices, access point sentences, UniFi sentence)` for Wi-Fi."""
    out, aps = [], []
    by_ap: dict[str, list[dict]] = {}
    for c in _hung_clients(house, now):
        by_ap.setdefault(c["ap_mac"], []).append(c)
        ap, _e = ap_name(house, c["ap_mac"])
        radio = f" on its {c['band']} radio" if c["band"] else ""
        said = (f"connected to {ap}{radio} but not answering "
                f"since {when(c['since'])}")
        out.append({"entity": c["own"][0], "devices": c["devices"],
                    "name": c["name"], "network": "Wi-Fi",
                    "old": ("net.wifi_hung", c["tracker"]),
                    "said": said, "about": said + _hung_about(house, c),
                    "value": "connected but unavailable", "fix": "hung"})
    gone = {e["entity"] for e in left_out.split(house, out, CONNECTIVITY, now)[1]}
    for mac, clients in by_ap.items():
        clients = [c for c in clients if c["own"][0] not in gone]
        if len(clients) > 1:
            ap, _e = ap_name(house, mac)
            aps.append(f"{len(clients)} of them hang on {ap} at once, which "
                       "is the access point's radio rather than the devices.")
    hist, cands, drops, counted, days = _counted_drops(snap, now)
    hung = {d for c in _hung_clients(house, now) for d in c["devices"]}
    for c in cands:
        if set(c["devices"]) & hung:
            continue
        states = {st for _t, st in _rows(hist, c["tracker"])}
        if "not_home" in states or "home" not in states:
            continue
        spells = drops[c["probe"]]
        if len(spells) < FLAP_MIN_SPELLS or now - spells[-1] > RECENT_S:
            continue
        out.append({"entity": c["probe"], "devices": c["devices"],
                    "name": c["name"], "network": "Wi-Fi",
                    "old": ("net.wifi_flapping", c["probe"]),
                    "said": f"dropped {len(spells)} times in {days} days, "
                            f"last {when(spells[-1])}",
                    "value": f"{len(spells)} drops", "fix": "flapping"})
    said = ""
    if len(counted) >= UNIFI_DROPS_MIN and now - counted[-1] <= RECENT_S:
        said = (f"Every UniFi tracker also went unavailable together "
                f"{len(counted)} times in {days} days, last "
                f"{when(counted[-1])}: {_UNIFI_KEY_WORDS}, and those minutes "
                "are not counted against any device.")
    return out, aps, said


def _hung_about(house: House, client: dict) -> str:
    """What a hung client IS and what stopped with it, off the device
    registry: its model and maker, and its own entities (all unavailable,
    or it would not be hung) and those of the devices that report through
    it. A gateway for soil sensors was called a weather station and said
    to be offline with nothing about the sensors that went with it. "" when
    the registry says neither."""
    devs = [house.devices[d] for d in client.get("devices") or ()
            if d in house.devices]
    said = house.device_said(devs[0]) if devs else ""
    stopped = list(client.get("own") or ())
    for dev in devs:
        stopped += [e for e in house.served_by(str(dev.get("id") or ""))
                    if (house.states.get(e) or {}).get("state")
                    == "unavailable" and e not in stopped]
    out = ""
    if said:
        out += f" ({said if said.startswith('made by') else 'a ' + said})"
    if len(stopped) > 1:
        out += (f", and {house.dependents_said(stopped)} stopped "
                "with it")
    return out


def _cell(house: House, device_id: str) -> str:
    """", battery type CR2032" for a device something says it of, or ""."""
    from . import _batteries  # noqa: PLC0415 — each imports the other
    kind = _batteries.battery_type(house, device_id)
    return f", battery type {kind}" if kind else ""


def _zwave_entries(house: House, now: float) -> tuple[list, int]:
    out = []
    for n in _silent_nodes(house, now):
        quiet = now - n["seen"]
        wake = (f", {int(quiet // n['interval'])} wake-ups missed"
                if n["interval"] else "")
        out.append({"entity": n["entity"], "devices": [n["device_id"]],
                    "name": n["name"], "network": "Z-Wave",
                    "old": ("net.zwave_silent", n["entity"]),
                    "said": f"not heard from since {when(n['seen'])}{wake}"
                            + _cell(house, n["device_id"]),
                    "value": f"silent {_span(quiet)}", "fix": "zwave",
                    "serious": quiet >= 7 * DAY})
    return out, sum(1 for _ in _zwave_nodes(house))


def _zigbee_entries(house: House, now: float) -> tuple[list, int]:
    out, total = [], 0
    for dev, reg, entity in zigbee_devices(house):
        total += 1
        if zigbee_quiet(dev, now) != "quiet":
            continue
        seen = parse_ts(dev.get("last_seen")) or now
        out.append({"entity": entity,
                    "devices": [str(dev.get("device_reg_id") or "")],
                    "name": zigbee_name(dev, reg, house), "network": "Zigbee",
                    "old": ("net.zigbee_silent", entity),
                    "said": f"quiet since {when(seen)}"
                            + ("" if _zha_mains(dev) or not reg
                               else _cell(house, reg["id"])),
                    "value": f"quiet {_span(now - seen)}",
                    "fix": "zigbee_mains" if _zha_mains(dev) else "zigbee"})
    return out, total


_FIXES = {
    "hung": ("Wi-Fi, still connected: block and unblock it in the UniFi "
             "Network app, or power-cycle it."),
    "flapping": ("Wi-Fi, dropping: check its signal in the UniFi Network "
                 "app and move it or the access point closer, or give it a "
                 "2.4 GHz network of its own with band steering off."),
    "zwave": ("Z-Wave: wake it and check its battery; if it does not answer, "
              "re-interview it from its device page."),
    "zigbee_mains": ("Zigbee, plugged in: check it still has power (a socket "
                     "or a wall switch turned off is the usual cause)."),
    "zigbee": ("Zigbee, on a battery: press its button and check its "
               "battery; re-pair it near the coordinator if it does not "
               "come back."),
}


# What To Do says for a device that dropped off, by the same kinds as
# `_FIXES`: the job the headline names, the line under it for one device,
# and the line for several. Composed from these parts ONCE, with the names
# in hand (`todo_words`), because a fix is a paragraph with a label and a
# pronoun in every clause, and a headline cut out of it dangled (#879).
_JOBS = {
    "hung": ("Reconnect {thing}",
             "Block and unblock it in the UniFi Network app, or power-cycle it.",
             "Block and unblock each one in the UniFi Network app, or "
             "power-cycle it."),
    "flapping": ("Move {thing} nearer the access point",
                 "Check its signal in the UniFi Network app; if it still "
                 "drops, give it a 2.4 GHz network of its own.",
                 "Check each one's signal in the UniFi Network app; give any "
                 "that still drop a 2.4 GHz network of their own."),
    "zwave": ("Wake {thing}",
              "Check its battery; if it does not answer, re-interview it "
              "from its device page.",
              "Check each one's battery; re-interview any that do not "
              "answer from their device pages."),
    "zigbee_mains": ("Check the power to {thing}",
                     "A socket or a wall switch turned off is the usual cause.",
                     "A socket or a wall switch turned off is the usual cause."),
    "zigbee": ("Wake {thing}",
               "Press its button and check its battery; if it stays quiet, "
               "re-pair it near the coordinator.",
               "Press each one's button and check its battery; re-pair any "
               "that stay quiet near the coordinator."),
}
# What a device of each kind is called when no name for it survives.
_KIND_NOUN = {"hung": "Wi-Fi device", "flapping": "Wi-Fi device",
              "zwave": "Z-Wave device", "zigbee_mains": "Zigbee device",
              "zigbee": "Zigbee device"}
UNIFI_TODO = ("Keep the UniFi Network application reachable",
              "Every UniFi tracker drops at once when Home Assistant loses "
              "the controller.")
TODO_HEADLINE_MAX = 80
TODO_LINE_MAX = 140


# The longest a device's name may be inside a headline: past it the name
# is shortened on a word, so the headline keeps its job and its length.
TODO_NAME_MAX = 40


def the_name(name: str) -> str:
    """`_the`, for another check's To Do words."""
    return _the(name)


def _the(name: str) -> str:
    """A device's name as the object of a sentence: "the Hall sensor",
    but never "the the porch light", "The Reading lamp" mid-sentence, "the
    A Zigbee device" or "the Sam's phone"."""
    name = textclip.clip(" ".join(str(name or "").split()), TODO_NAME_MAX) \
        or "a device"
    m = re.match(r"(?i)^(the|a|an)\s+", name)
    if m:
        return m.group(1).lower() + name[m.end(1):]
    if re.match(r"^[\w-]+['’]s\b", name):
        return name
    return f"the {name}"


def _thing(names: list[str], total: int, noun: str, cap: int) -> str:
    """The devices a headline names: one, two, or the first two and how
    many more; the kind and count when no name survived. Fitted to ``cap``
    characters by naming fewer, never by cutting a name."""
    total = max(total, len(names))
    # Two devices with one name are one name and a count, never "the Porch
    # sensor and the Porch sensor".
    names = list(dict.fromkeys(n for n in names if str(n or "").strip()))
    if not names:
        return (f"the quiet {noun}" if total <= 1
                else f"the {count(total, noun)}")
    if total == 1:
        return _the(names[0])
    options = []
    if total == 2 and len(names) >= 2:
        options.append(f"{_the(names[0])} and {_the(names[1])}")
    if len(names) >= 2 and total > 2:
        options.append(f"{_the(names[0])}, {_the(names[1])} and "
                       f"{total - 2} more")
    options.append(f"{_the(names[0])} and {total - 1} more")
    for option in options:
        if len(option) <= cap:
            return option
    # Names too long for a headline: the kind and the count, which the
    # card's own detail then names.
    return f"the {count(total, noun)}"


def todo_words(kinds: list[str], names_by_kind: dict[str, list[str]],
               totals: dict[str, int] | None = None) -> tuple[str, str]:
    """`(headline, line)` for a To Do about devices that dropped off.

    The headline names the devices and the job ("Wake the Hall sensor");
    the line says how, and what to do if that fails, in one sentence; a
    pronoun in the line is singular only under a headline naming one
    device. Several kinds at once are one errand, "Bring back …", with each
    kind's job on the line. `unifi` is the controller, which has no device.
    """
    totals = totals or {}
    kinds = [k for k in kinds if k in _JOBS or k == "unifi"]
    devices = [k for k in kinds if k in _JOBS]
    if not devices:
        return UNIFI_TODO if "unifi" in kinds else ("", "")
    n_of = {k: max(int(totals.get(k) or 0), len(names_by_kind.get(k) or []))
            for k in devices}
    if len(devices) == 1:
        kind = devices[0]
        job, one, many = _JOBS[kind]
        room = TODO_HEADLINE_MAX - len(job.format(thing=""))
        thing = _thing(names_by_kind.get(kind) or [], n_of[kind],
                       _KIND_NOUN[kind], room)
        line = one if max(n_of[kind], 1) == 1 else many
        if "unifi" in kinds:
            line = f"{line} {UNIFI_TODO[1]}"
        return _cap(job.format(thing=thing)), _line(line)
    every = [n for k in devices for n in (names_by_kind.get(k) or [])]
    total = sum(max(n_of[k], 1) for k in devices)
    head = "Bring back {thing}"
    thing = _thing(every, total, "device",
                   TODO_HEADLINE_MAX - len(head.format(thing="")))
    jobs = []
    for kind in devices:
        job = _JOBS[kind][0]
        named = names_by_kind.get(kind) or []
        jobs.append(job.format(thing=_thing(named, n_of[kind],
                                            _KIND_NOUN[kind], 60)))
    line = "; ".join(j[0].lower() + j[1:] for j in jobs)
    return _cap(head.format(thing=thing)), _line(line[0].upper() + line[1:] + ".")


def _cap(text: str) -> str:
    return text if len(text) <= TODO_HEADLINE_MAX else \
        text[:TODO_HEADLINE_MAX - 1].rsplit(" ", 1)[0] + "…"


def _line(text: str) -> str:
    """The line, whole clauses first: past the budget it ends at the last
    "; " that fits, never mid-word."""
    if len(text) <= TODO_LINE_MAX:
        return text
    cut = text[:TODO_LINE_MAX].rfind("; ")
    if cut > 40:
        return text[:cut] + "."
    return text[:TODO_LINE_MAX - 1].rsplit(" ", 1)[0] + "…"


# How the connectivity row's detail lists a device (`connectivity`'s
# `phrases`), and how it counts them, for a To Do filed before the row
# carried its own words: the names survive only there.
_DETAIL_DEVICE_RE = re.compile(r"(?:: |; )([^;]+?) \((Wi-Fi|Z-Wave|Zigbee)\), ")
_DETAIL_COUNT_RE = re.compile(r"^(\d+) devices are|^One device is")
_DETAIL_MORE_RE = re.compile(r"; and (\d+) more\.")


def todo_words_stored(source: str, fix: str, detail: str,
                      claim: str = "") -> tuple[str, str] | None:
    """`(headline, line)` for a To Do item a quiet-device check filed before
    it wrote its own, from what the item kept: the kinds are the `_FIXES`
    sentences its fix is made of (matched exactly), the names are the ones
    its detail lists. None for an item this cannot read, which then takes
    the generic wording."""
    if source == _trigger_words.SOURCE:
        return _trigger_words.stored(source, detail, claim)
    fix = " ".join(str(fix or "").split())
    detail = " ".join(str(detail or "").split())
    if source in (f"check:{CONNECTIVITY}", f"check:{SILENT}"):
        kinds = [k for k, said in _FIXES.items() if said in fix]
        if "UniFi: check the UniFi Network application" in fix:
            kinds.append("unifi")
        if not kinds:
            return None
        network_kinds = {"Wi-Fi": [k for k in kinds if k in ("hung", "flapping")],
                         "Z-Wave": ["zwave"] if "zwave" in kinds else [],
                         "Zigbee": [k for k in kinds
                                    if k in ("zigbee", "zigbee_mains")]}
        names: dict[str, list[str]] = {}
        named = 0
        for name, network in _DETAIL_DEVICE_RE.findall(detail):
            options = network_kinds.get(network) or []
            if len(options) == 1:
                names.setdefault(options[0], []).append(name.strip())
                named += 1
        m = _DETAIL_COUNT_RE.search(detail)
        listed = int(m.group(1) or 1) if m and m.group(1) else (1 if m else 0)
        devices = [k for k in kinds if k in _JOBS]
        totals = {}
        if len(devices) == 1:
            more = _DETAIL_MORE_RE.search(detail)
            totals[devices[0]] = max(listed, named + int(more.group(1) if more else 0))
        elif named < listed:
            # Which kind the unnamed ones are is not on the item: the
            # headline counts them all and the line names only who it can.
            names = {}
        return todo_words(kinds, names, totals)
    if source == "check:dev.zha_unseen":
        m = re.match(r"^(?:(\d+): (.*?)|([^.]+?))\. The quietest is ", detail)
        names, total = [], 1
        if m and m.group(1):
            total = int(m.group(1))
            listed = re.sub(r" and \d+ more$", "", m.group(2))
            names = [n.strip() for n in listed.split(", ") if n.strip()]
        elif m:
            names = [m.group(3).strip()]
        return todo_words(["zigbee"], {"zigbee": names}, {"zigbee": total})
    return None


def _house_has(house: House, platforms) -> bool:
    return any(str(r.get("platform") or "") in platforms for r in house.entities)


def connectivity_headline(listed: list[dict]) -> str:
    """The connectivity row's headline from what its devices were found to
    be (#1326): off the network (hung, silent, quiet) or dropping again and
    again (`flapping`), read off each entry's kind."""
    dropping = [e for e in listed if e.get("fix") == "flapping"]
    off = [e for e in listed if e.get("fix") != "flapping"]
    if len(listed) == 1:
        name = str(listed[0].get("name") or "A device")
        name = name[:1].upper() + name[1:]
        return (f"{name} keeps dropping off the network" if dropping
                else f"{name} is off the network")
    if not off:
        return CONNECTIVITY_TEXT
    if not dropping:
        return f"{len(off)} devices are off the network"
    return (f"{count(len(off), 'device')} "
            f"{'is' if len(off) == 1 else 'are'} off the network and "
            f"{len(dropping)} {'keeps' if len(dropping) == 1 else 'keep'} "
            "dropping off")


def list_said(phrases: list[str]) -> str:
    """The devices a card lists, each in its own words: every one while the
    list fits the card, else the first few and how many more."""
    shown = (phrases if len("; ".join(phrases)) <= DETAIL_LIST_BUDGET
             else phrases[:DETAIL_NAMES])
    rest = len(phrases) - len(shown)
    return "; ".join(shown) + (f"; and {rest} more" if rest else "")


def _could_look(house: House, snap: dict, networks) -> None:
    """Raise unless every one of these networks the house has was read."""
    available = snap.get("available") or {}
    for network_name in networks:
        key, platforms = SOURCES[network_name]
        if not available.get(key) and _house_has(house, platforms):
            raise CouldNotLook(f"the {network_name} record ({key}) could not "
                               "be read, and a device missing from it is not "
                               "a device that came back")


def _answered_as_one_card(house: House, entity: str) -> bool:
    """An answer given about a Z-Wave or Zigbee device while the Wi-Fi rule
    listed it too: a Wrong, a rule on it or its room, or an open To Do. It
    still holds here. An answer to the whole rule was about devices dropping
    off Wi-Fi and is not one, and nothing holds a safety device."""
    if house._never_whole(entity, SILENT):  # noqa: SLF001
        return False
    rule = (house.withheld_by(entity, CONNECTIVITY)
            or house.answered_off(entity, CONNECTIVITY))
    return (bool(rule) and rule.get("scope") != "check") \
        or house.acknowledged(entity, CONNECTIVITY)


def _listed(house: House, entries: list[dict], check_id: str) -> list[dict]:
    """The devices of these a card may list: never something a person
    carries, one they answered about, or the same one twice."""
    listed: list[dict] = []
    for e in entries:
        if not e["entity"] or _carried(house, e["devices"], e["entity"]):
            continue
        old_check, old_subject = e["old"]
        if not house.should_report(e["entity"], check_id):
            continue
        if old_subject and not house.should_report(old_subject, old_check):
            continue
        if any(x["entity"] == e["entity"] for x in listed):
            continue
        listed.append(e)
    return listed


def connectivity(snap: dict, now: float) -> list[dict]:
    """The devices dropping off Wi-Fi, one card."""
    house = House(snap)
    _could_look(house, snap, ("Wi-Fi",))
    wifi, ap_lines, unifi_line = _wifi_entries(house, snap, now)
    listed, out = left_out.split(
        house, _listed(house, wifi, CONNECTIVITY), CONNECTIVITY, now, note=True)
    return _drop_card(house, listed, CONNECTIVITY, CONNECTIVITY_TEXT, ap_lines,
                      unifi_line, out)


def silent(snap: dict, now: float) -> list[dict]:
    """The Z-Wave and Zigbee devices that stopped reporting, one card."""
    house = House(snap)
    _could_look(house, snap, ("Z-Wave", "Zigbee"))
    entries: list[dict] = []
    aside: list[dict] = []
    for name, (found, total) in (("Z-Wave", _zwave_entries(house, now)),
                                 ("Zigbee", _zigbee_entries(house, now))):
        # One left out is known to be gone, and is no sign the mesh is.
        found, out = left_out.split(house, found, SILENT, now, note=True)
        aside += out
        total -= len(out)
        if len(found) >= MASS_MIN and len(found) >= MASS_SHARE * total:
            house.gave_up(SILENT, [{"entity_id": e["entity"],
                                    "text": e["name"]} for e in found],
                          f"{len(found)} of {total} {name} devices went quiet "
                          "at once: that is a restart or the network itself, "
                          "not the devices", kind="cap")
            continue
        entries += found
    listed, out = ([e for e in _listed(house, rows, SILENT)
                    if not _answered_as_one_card(house, e["entity"])]
                   for rows in (entries, aside))
    return _drop_card(house, listed, SILENT, SILENT_TEXT, out=out)


# How the card's detail closes, and how the one a muted rule still raises
# does, so that it does not read as the mute having failed.
TAKEN_OFF = ("Devices that came back are taken off this list, and a restart, "
             "or many devices at once, is not counted.")
PAST_MUTE = ("You asked brAIn not to raise reports like this. It still raises "
             "one about a lock, an alarm, a leak, smoke or gas detector, or a "
             "device on your protected list.")


def _drop_card(house: House, listed: list[dict], check_id: str, text: str,
               ap_lines=(), unifi_line: str = "", out=()) -> list[dict]:
    """The one card for the devices this rule lists, and the smaller card
    that is raised in its place while the rule is muted (`triage.unmuted`):
    the devices on it no correction may stand down (a lock, a leak or smoke
    detector, a protected thing)."""
    order = {"Wi-Fi": 0, "Z-Wave": 1, "Zigbee": 2}
    listed, out = (sorted(rows, key=lambda e: (order[e["network"]], e["name"]))
                   for rows in (listed, out))
    row = _drop_row(listed, text, ap_lines, unifi_line, out=out)
    if row is None:
        return []
    row.update(left_out.fields(house, check_id, listed, out))
    kept = _drop_row([e for e in listed
                      if house._never_whole(e["entity"], check_id)],  # noqa: SLF001
                     text, closing=PAST_MUTE)
    if kept is None:
        # Nothing on it a mute may not cover, which ends the smaller card
        # (`triage.as_raised`).
        return [{**row, "_past_mute": {}}]
    # Nor held on Wrongs given about the rule's other devices
    # (`triage._record_held`): the row names no one entity for
    # `checks._own_evidence` to read the floor off.
    floor = {"_floor": "it lists a device that keeps the home safe"}
    return [{**row, **floor, "_past_mute": {**kept, **floor}}]


def _drop_row(listed: list[dict], text: str, ap_lines=(),
              unifi_line: str = "", closing: str = TAKEN_OFF,
              out=()) -> dict | None:
    if not listed and not unifi_line:
        return None
    phrases = [f"{e['name']} ({e['network']}), {e['said']}" for e in listed]
    # Every device while the list fits the card's detail, and a count only
    # past that (#1334): "and 2 more" under a list that had room is a list
    # cut for nothing. What a device is and what stopped with it
    # (`_hung_about`) is said only while every device still fits with it.
    about = [f"{e['name']} ({e['network']}), {e.get('about') or e['said']}"
             for e in listed]
    if len("; ".join(about)) <= DETAIL_LIST_BUDGET:
        phrases = about
    detail = ""
    if listed:
        detail = (("One device is" if len(listed) == 1 else
                   f"{len(listed)} devices are")
                  + " off the network for hours or keep dropping off: "
                  + list_said(phrases) + ". " + left_out.said(out) + " "
                  + " ".join(ap_lines) + " " + closing)
    elif out:
        detail = left_out.said(out)
    # `detail` is what `refresh_details` compares; what a card shows says
    # the controller line in the household's words beside it.
    shown_detail = detail
    if unifi_line:
        detail = f"{detail} {unifi_line}".strip()
        shown_detail = f"{shown_detail} {unifi_shown(unifi_line)}".strip()
    kinds = []
    for e in listed:
        if e["fix"] not in kinds:
            kinds.append(e["fix"])
    fix = " ".join(_FIXES[k] for k in kinds)
    names_by_kind: dict[str, list[str]] = {}
    for e in listed:
        names_by_kind.setdefault(e["fix"], []).append(e["name"])
    todo_text, todo_line = todo_words(kinds + (["unifi"] if unifi_line else []),
                                      names_by_kind)
    if unifi_line:
        fix = (fix + " UniFi: check the UniFi Network application stays up "
               "and reachable from Home Assistant.").strip()
    return {
        "text": text,
        # What the card says over that key: what the devices were found to
        # be, silent or dropping, never one stock verb for both (#1326).
        **({"headline": connectivity_headline(listed)} if listed else {}),
        "detail": " ".join(detail.split()),
        **({"shown_detail": " ".join(shown_detail.split())}
           if shown_detail != detail else {}),
        "fix": fix,
        # What To Do says when this becomes one: composed once from the
        # devices and their kinds (`todo_words`), never cut out of `fix`.
        "todo_text": todo_text,
        "todo_line": todo_line,
        "severity": ("serious" if any(e.get("serious") for e in listed)
                     else "warning"),
        "fixable": False,
        # Filed on no one entity: the row is about every device it lists
        # (`items`), and an entity_id would stay the first device's after
        # that one came back, since the store refreshes the rest in place.
        "entity_id": "",
        **({"items": [e["entity"] for e in listed]} if listed else
           {"integration": "unifi"}),
        "evidence": [{"entity": e["entity"], "value": e["value"], "when": ""}
                     for e in listed[:8]],
    }


# ---------------------------------------------------------------------------
# net.bluetooth_faint — a Bluetooth device heard only faintly
# ---------------------------------------------------------------------------

# Below this a BLE advertisement is barely heard: one wall more, or a
# fridge door, and the device drops out between readings.
BLUETOOTH_FAINT_DBM = -90
# A signal is a level that moves around its line, and one reading under it
# is not a device with a problem (#877: a device filed on one pass and
# cleared on the next). A device is faint once it has read at or under the
# floor on passes spanning `BLUETOOTH_PERSIST_S`, and stays faint until it
# reads more than `BLUETOOTH_RECOVER_DB` above it (`stamp_faint`).
BLUETOOTH_PERSIST_S = 2 * 3600
BLUETOOTH_RECOVER_DB = 5
# And a faint number is not a fault on its own: a device heard at -95 dBm
# that reports at its usual pace is fine (#877: well over a thousand
# readings a day, filed as "late or not at all"). The evidence is Home
# Assistant's own verdict that its readings stopped arriving: the device
# went unavailable at least `BLUETOOTH_MIN_DROPS` times in the past
# `BLUETOOTH_HISTORY_HOURS`, or it is unavailable now.
BLUETOOTH_HISTORY_HOURS = 48
BLUETOOTH_MIN_DROPS = 2
BLUETOOTH_FETCH_MAX = 80
BLUETOOTH_ENTITIES_PER_DEVICE = 4
# A device the household answered Done or To Do about is filed again, in
# new words, only when it is this much fainter than when they answered.
BLUETOOTH_WORSE_DB = 8


def _loaded(snap: dict, domain: str) -> list[dict]:
    return [e for e in snap.get("config_entries") or ()
            if isinstance(e, dict) and e.get("domain") == domain
            and e.get("state") == "loaded"]


def bluetooth_absent(snap: dict) -> str | None:
    return None if _loaded(snap, "bluetooth") else "Bluetooth is not set up"


def _bt_macs(dev: dict) -> list[str]:
    return [str(c[1]).lower() for c in dev.get("connections") or ()
            if isinstance(c, (list, tuple)) and len(c) == 2
            and c[0] == "bluetooth"]


def bluetooth_proxies(snap: dict, house: House) -> list[dict]:
    """The house's ESPHome Bluetooth proxies and whether each answers:
    ``[{device, name, area, up}]``, sorted by name. A proxy is an ESPHome
    device carrying a Bluetooth address (Home Assistant records one for a
    device that relays Bluetooth). It answers while its ESPHome entry is
    loaded and not every one of its entities reads unavailable."""
    esphome = {str(e.get("entry_id")): str(e.get("state") or "")
               for e in snap.get("config_entries") or ()
               if isinstance(e, dict) and e.get("domain") == "esphome"}
    out = []
    for dev_id, dev in house.devices.items():
        if not _bt_macs(dev):
            continue
        ents = [str(r["entity_id"]) for r in house.entities
                if r.get("device_id") == dev_id and r.get("entity_id")]
        entries = [esphome[e] for e in dev.get("config_entries") or ()
                   if e in esphome]
        if not entries and not any(
                (house.registry.get(e) or {}).get("platform") == "esphome"
                for e in ents):
            continue
        states = [str((house.states.get(e) or {}).get("state") or "")
                  for e in ents if e in house.states]
        up = (all(st == "loaded" for st in entries)
              and not (states and all(st == "unavailable" for st in states)))
        out.append({"device": dev_id, "name": house.device_name(dev),
                    "area": str(dev.get("area_id") or ""), "up": up,
                    "entities": ents})
    return sorted(out, key=lambda p: p["name"].lower())


def _proxies_said(proxies: list[dict]) -> str:
    if not proxies:
        return ""
    listed = ", ".join(f"{p['name']} ({'answering' if p['up'] else 'offline'})"
                       for p in proxies)
    return (f" This house's Bluetooth proxies: {listed}.")


def stamp_faint(heard: dict, addresses: set[str], ledger: dict | None,
                now: float) -> dict:
    """``{address: first read faint}`` for the registered Bluetooth devices
    (``addresses``) heard faintly on this pass, carried across passes by
    the collector (`snapshot._stamp_bluetooth`). A device already faint
    stays faint until it reads more than `BLUETOOTH_RECOVER_DB` above the
    floor; one that has not been heard, or reads above that, drops out.
    A new one is stamped now — including on the first pass after an
    update, so one reading is never persistence."""
    ledger = ledger or {}
    out: dict = {}
    for addr, rssi in (heard or {}).items():
        addr = str(addr).lower()
        if addr not in addresses or not isinstance(rssi, (int, float)):
            continue
        line = BLUETOOTH_FAINT_DBM + (BLUETOOTH_RECOVER_DB if addr in ledger else 0)
        if rssi <= line:
            since = ledger.get(addr)
            out[addr] = float(since) if isinstance(since, (int, float)) else float(now)
    return out


def _bt_registered(snap: dict) -> set[str]:
    return {m for d in snap.get("devices") or () if isinstance(d, dict)
            for m in _bt_macs(d)}


def _bt_candidates(snap: dict, house: House) -> list[tuple[str, dict, list[str]]]:
    """``[(device_id, device, [entity_id])]`` for every registered Bluetooth
    device that is not a proxy and is heard near or under the floor: what
    the collector fetches history for and what the check judges, so the
    two agree (`bluetooth_history_candidates`)."""
    heard = {str(a).lower(): r for a, r in
             ((snap.get("bluetooth") or {}).get("rssi") or {}).items()}
    proxy_ids = {p["device"] for p in bluetooth_proxies(snap, house)}
    out = []
    for dev_id, dev in sorted(house.devices.items()):
        if dev_id in proxy_ids:
            continue
        rssi = [heard[m] for m in _bt_macs(dev)
                if isinstance(heard.get(m), (int, float))]
        if not rssi or max(rssi) > BLUETOOTH_FAINT_DBM + BLUETOOTH_RECOVER_DB:
            continue
        ents = [str(r.get("entity_id")) for r in house.entities
                if r.get("device_id") == dev_id and r.get("entity_id")
                and not r.get("disabled_by")]
        if ents:
            out.append((dev_id, dev, ents[:BLUETOOTH_ENTITIES_PER_DEVICE]))
    return out


def bluetooth_history_candidates(snap: dict) -> list[str]:
    """The entities whose recent history says whether a faint Bluetooth
    device's readings arrive: what the collector fetches and
    `bluetooth_faint` reads."""
    out: list[str] = []
    for _id, _dev, ents in _bt_candidates(snap, House(snap)):
        out.extend(ents)
    return out[:BLUETOOTH_FETCH_MAX]


def _bt_drops(hist: dict, ents: list[str]) -> list[float]:
    """The moments a device went unavailable: any of its entities, one
    moment for entities that went together."""
    out: list[float] = []
    for t in sorted(t for e in ents for t in _went_down(_rows(hist, e))):
        if not out or t - out[-1] > MASS_WINDOW_S:
            out.append(t)
    return out


def _bt_missed(snap: dict, ents: list[str], now: float,
               mass: list[float]) -> dict | None:
    """When a device's readings stopped arriving in the window: ``{drops:
    [ts], down: bool}`` — the moments it went unavailable, less any at a
    moment many devices went together or round a restart of Home Assistant
    (neither is this device's signal), and whether its newest reading is
    unavailable. None when the recorder had none of its entities: no
    evidence either way."""
    hist = (snap.get("bluetooth_history") or {}).get("entities") or {}
    have = [e for e in ents if e in hist]
    if not have:
        return None
    start = now - BLUETOOTH_HISTORY_HOURS * 3600
    starts = ha_starts(snap)
    drops = [t for t in _bt_drops(hist, have)
             if t >= start and not _near(t, mass)
             and not any(abs(t - s) <= RESTART_WINDOW_S for s in starts)]
    down = any((_rows(hist, e) or [(0, "")])[-1][1] == "unavailable"
               for e in have)
    return {"drops": drops, "down": down}


def bluetooth_faint(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    bt = snap.get("bluetooth") or {}
    heard = {str(a).lower(): r for a, r in (bt.get("rssi") or {}).items()}
    # Read faint on passes spanning `BLUETOOTH_PERSIST_S` (`stamp_faint`).
    # A snapshot nothing stamped cannot say a reading persisted, and one
    # reading is not a finding.
    since = {str(a).lower(): v for a, v in (bt.get("faint_since") or {}).items()
             if isinstance(v, (int, float))}
    candidates = _bt_candidates(snap, house)
    # Many devices dropping out at one moment is a restart or the adapter,
    # never each device's own signal.
    hist = (snap.get("bluetooth_history") or {}).get("entities") or {}
    every = {dev_id: _bt_drops(hist, ents) for dev_id, _d, ents in candidates}
    mass = _mass_moments(every, max(3, len(every) // 2)) if every else []
    ents_of = {dev_id: ents for dev_id, _d, ents in candidates}
    # What already relays Bluetooth here, and whether it answers — read
    # before any step suggests new hardware (#770).
    proxies = bluetooth_proxies(snap, house)
    proxy_ids = {p["device"] for p in proxies}
    offline = [p for p in proxies if not p["up"]]
    by_room = {p["area"]: p for p in offline if p["area"]}
    listed = _proxies_said(proxies)
    faint = []
    for dev_id, dev in sorted(house.devices.items()):
        if dev_id in proxy_ids or dev_id not in ents_of:
            continue
        macs = _bt_macs(dev)
        rssi = [heard[m] for m in macs if isinstance(heard.get(m), (int, float))]
        stamps = [since[m] for m in macs if m in since]
        if not rssi or not stamps or now - min(stamps) < BLUETOOTH_PERSIST_S:
            continue
        entity = ents_of[dev_id][0]
        if not house.should_report(entity, "net.bluetooth_faint"):
            continue
        missed = _bt_missed(snap, ents_of[dev_id], now, mass)
        if missed is None or not (missed["down"]
                                  or len(missed["drops"]) >= BLUETOOTH_MIN_DROPS):
            continue
        faint.append((max(rssi), dev, entity, missed))
    rows = []
    # One cause, one row: every device heard faintly in the room of a
    # proxy that is offline is that proxy's to fix.
    near: dict[str, list] = {}
    alone = []
    for rssi, dev, entity, missed in faint:
        proxy = by_room.get(house.area_id_of(entity))
        if proxy:
            near.setdefault(proxy["device"], []).append((rssi, dev, entity))
        else:
            alone.append((rssi, dev, entity, missed))
    for proxy in offline:
        group = near.get(proxy["device"])
        if not group:
            continue
        anchor = proxy["entities"][0] if proxy["entities"] else group[0][2]
        if not house.should_report(anchor, "net.bluetooth_faint"):
            continue
        names = [house.device_name(dev) for _r, dev, _e in group]
        heard_at = "; ".join(f"{house.device_name(dev)} at {r:g} dBm"
                             for r, dev, _e in group)
        rows.append({
            "text": f"{proxy['name']} is offline and Bluetooth devices near "
                    "it are barely heard",
            "detail": (f"{proxy['name']} relays Bluetooth in the "
                       f"{house.areas.get(proxy['area'], 'same room')} and "
                       "is not answering, so what is near it is heard only "
                       f"faintly from further away: {heard_at} (at or under "
                       f"{BLUETOOTH_FAINT_DBM} is faint)." + listed),
            "fix": (f"Bring {proxy['name']} back first: check it has power "
                    "and is on the Wi-Fi. "
                    + _and_names(names) + " should be heard properly again "
                    "once it answers."),
            "severity": "info",
            "fixable": False,
            "entity_id": anchor,
            "items": [e for _r, _d, e in group],
            "_rssi": min(r for r, _d, _e in group),
        })
    first = (f"Bring {_and_names([p['name'] for p in offline])} back first: "
             "it is a Bluetooth proxy this house already has, and it is "
             "offline. If it is still faint after that, "
             if offline else "")
    for rssi, dev, entity, missed in alone:
        step = ("move the Bluetooth adapter or an ESPHome Bluetooth proxy "
                "closer to it, or add a proxy in that room; a USB adapter "
                "on an extension cable away from USB 3 ports helps too.")
        name = house.device_name(dev)
        # Answered Done or To Do and still faint is the answer holding
        # (`findings_store.HELD_THROUGH_DONE`); much fainter than it was
        # then is news, said in new words so the answer does not swallow it.
        at = house.acknowledged_level(entity, "net.bluetooth_faint")
        worse = (house.acknowledged(entity, "net.bluetooth_faint")
                 and at is not None and rssi <= at - BLUETOOTH_WORSE_DB)
        drops = missed["drops"]
        lost = (f"it went unavailable {count(len(drops), 'time')} in the past "
                f"{BLUETOOTH_HISTORY_HOURS} hours, last {when(drops[-1])}"
                if drops else "")
        if missed["down"]:
            lost = (lost + ", and is unavailable now") if lost else \
                "it is unavailable now"
        rows.append({
            "text": (f"{name} is heard ever more faintly over Bluetooth"
                     if worse else f"{name} is barely heard over Bluetooth"),
            "detail": (f"The strongest receiver hears it at {rssi:g} dBm "
                       f"(at or under {BLUETOOTH_FAINT_DBM} is faint), and its "
                       f"readings are not all arriving: {lost}."
                       + house.placed(entity, name)
                       + listed),
            "fix": first + step if first else step[:1].upper() + step[1:],
            "severity": "info",
            "fixable": False,
            "entity_id": entity,
            "_rssi": rssi,
        })
    rows.sort(key=lambda r: r["_rssi"])
    for r in rows:
        r.pop("_rssi", None)
    if len(rows) > MAX_ROWS:
        house.gave_up("net.bluetooth_faint", rows[MAX_ROWS:],
                      "more faint Bluetooth devices than one card each can say")
        rows = rows[:MAX_ROWS]
    return rows


def _and_names(names: list[str]) -> str:
    names = [n for n in names if n]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]

WIFI = "Network (Wi-Fi)"
ZWAVE = "Network (Z-Wave)"
ZIGBEE = "Network (Zigbee)"
BLUETOOTH = "Network (Bluetooth)"

CHECKS = [
    # Every device dropping off Wi-Fi is one card (`connectivity`), and
    # every silent Z-Wave or Zigbee one another (`silent`); each replaced
    # the per-device checks it names.
    {"id": CONNECTIVITY, "area": "networks",
     "title": "Devices dropping off Wi-Fi", "source_title": WIFI,
     "needs": ("states", "registry"), "replaces": REPLACED + RETIRED,
     "run": connectivity},
    {"id": SILENT, "area": "networks",
     "title": "Z-Wave and Zigbee devices gone silent",
     "source_title": "Network (Z-Wave and Zigbee)",
     "needs": ("states", "registry"), "replaces": SILENT_REPLACED,
     "run": silent},
    {"id": "net.zwave_link", "area": "networks", "title": "Z-Wave nodes with a weak link",
     "source_title": ZWAVE, "needs": ("states", "registry", "zwave_nodes"),
     "run": zwave_link},
    {"id": "net.zigbee_weak", "area": "networks", "title": "Zigbee routers with a weak link",
     "source_title": ZIGBEE, "needs": ("registry", "zha_devices"),
     "run": zigbee_weak},
    {"id": "net.bluetooth_faint", "area": "networks",
     "title": "Bluetooth devices heard only faintly",
     "source_title": BLUETOOTH,
     "needs": ("registry", "config_entries", "bluetooth", "bluetooth_history"),
     "reads_history": True,
     "absent": bluetooth_absent, "run": bluetooth_faint},
]
