"""One snapshot of the house, fetched once, read by every check.

The shape every check reads (a key is absent, and marked unavailable, when
its fetch failed — a check whose ``needs`` include it then does not run,
and so cannot clear anything):

    now            epoch seconds
    states         {entity_id: {state, attributes, last_changed,
                    last_updated, last_reported}}
    entities       entity registry rows (entity_id, device_id, area_id,
                    platform, unique_id, disabled_by, hidden_by, name,
                    original_name, created_at)
    devices        device registry rows (id, name, name_by_user, area_id)
    areas          area registry rows (area_id, name)
    services       {"domain.service", ...}
    automations    the list in automations.yaml
    scripts        the mapping in scripts.yaml
    scenes         the list in scenes.yaml
    traces         {"automation.<config id>" | "script.<id>": [run, ...]} —
                    Core's own `trace/list` over the WebSocket, keyed the
                    way Core keys them (`domain.item_id`, the config id and
                    never the entity id), each run the `short_dict` Core
                    sends: `run_id`, `state`, `script_execution`,
                    `timestamp: {start, finish}`, `last_step`, `error`.
                    Oldest first. Unavailable when Core would not list
                    them, which is not a house where nothing has run
    stats          {entity_id: [{start, mean, min, max}]} — 7 daily rows
                    for every numeric measurement sensor
    battery_stats  {entity_id: [{start, mean}]} — 60 daily rows for every
                    battery sensor
    history_health {probed, cut: {eid: {history_ends, live_changed,
                    history_state, live_state}}, hours} — a few
                    recently-changed entities asked for over
                    `HISTORY_PROBE_HOURS`, and the ones whose history stops
                    before their own live last change. Unavailable when
                    Core would not answer, which is not a whole recorder
    recorder_filter {include, exclude} — the recorder's own blocks from
                    configuration.yaml (one `!include` followed); {} when
                    none or unreadable. Read with the probe, never marked
    dashboards     [{url_path, title, config}] — the storage-mode ones.
                    Empty on a house with only the Overview, and that IS
                    available; unavailable only when Core would not list
                    them. `stats`/`battery_stats` follow the same rule: a
                    recorder with nothing for these ids answers {} and is
                    available, a recorder that refused the command is not
    supervisor     {backups, addons, host, core} — the Supervisor's own
                    view: what has been backed up, which add-ons are
                    running, how full the disk is. Each add-on row carries
                    the `boot` and `state` from its own /info, because the
                    list endpoint does not say whether it was meant to run
    zha_devices    [{name, ieee, available, last_seen, lqi, rssi,
                    power_source, device_type, device_reg_id}] — absent
                    unless ZHA is installed, which makes the key unavailable
    zwave_nodes    {device_id: {status, statistics}} — Z-Wave JS's own
                    `zwave_js/node_status` and `zwave_js/node_statistics`
                    per node: its status (asleep/awake/alive/dead), when the
                    controller last heard from it (which a restart does not
                    reset) and its link's signal and round trip. `{}` and
                    available on a house with no Z-Wave; unavailable when
                    Core would not answer for any node
    zigbee_history {hours, entities: {entity_id: [history rows]}} — two days
                    of each plugged-in Zigbee device's entity, for
                    `net.zigbee_weak`. Unavailable when the recorder would
                    not answer (the check then files nothing: a weak link
                    is a finding only with the drops it caused).
    wifi_history   {days, entities: {entity_id: [history rows]}} — a week
                    of the UniFi trackers and one entity of each device they
                    track (`network.wifi_history_candidates`), bounded the
                    way the job history is. `{}` entities and available
                    with no UniFi clients; unavailable when the recorder
                    would not answer
    core_log       {hours, lines, groups: [{logger, domain, message, count,
                    first, last, ips}], warnings} — Core's live log (the
                    Supervisor's `/core/logs`), its errors folded by logger
                    and message (`integrations.summarise_log`), redacted;
                    `warnings` is the same of its warnings, each with the
                    `entities` it names. Unavailable
                    when the Supervisor would not hand it over
    repairs        [issue] — `repairs/list_issues`: what Home Assistant
                    itself has raised under Settings > System > Repairs
    energy_prefs   {configured, prefs} — `energy/get_prefs`; Core's "No
                    prefs" is `configured: False`, an answer, and any other
                    refusal leaves the key unavailable
    old_statistics {at, removed, disabled, spiked} — the statistics of
                    entities that are gone or disabled and the Energy
                    dashboard's meters whose history jumped, as the month's
                    look found them (`old_statistics.look`)
    custom_components {integrations: [{domain, name, mtime, dependencies,
                    after_dependencies}], referenced: [domain]} — the
                    manifests in /config/custom_components and which
                    domains a YAML file mentions (`load_custom_components`)
    bluetooth      {rssi: {address: dBm}, faint_since: {address: ts}} —
                    what Core's Bluetooth stack hears, off
                    `bluetooth/subscribe_advertisements`, and since when
                    each registered device has been heard faintly
                    (`network.stamp_faint`, kept across passes in
                    `BLUETOOTH_FAINT_FILE`); `{}` and available with no
                    Bluetooth set up, unavailable on a Core that will not
                    share it
    bluetooth_history {hours, entities: {entity_id: [history rows]}} — two
                    days of the Bluetooth devices heard near or under the
                    floor, for `net.bluetooth_faint`; unavailable when the
                    recorder would not answer
    labels         label registry rows (label_id, name) — best effort, an
                    empty list when Core would not list them
    config_entries [{entry_id, domain, title, state, source, disabled_by,
                    reason, failing_since}] — every integration entry and
                    whether it set itself up; a failing one carries when
                    brAIn first saw it failing (`system.stamp_failing`,
                    kept across passes in `ENTRY_FAILING_FILE`). Unavailable when Core would not answer, which
                    is a different claim from a house with nothing failing
    recorder       {db_bytes, db_path, purge_keep_days}
    brain_disk     {total, largest, largest_bytes, grown, grown_by,
                    grown_bytes} — what brAIn's own folder takes, its largest
                    folder and the one that grew most in a week, as
                    `panel/data_upkeep.py` last measured it. `{}` and available before the first measurement;
                    unavailable when the last one is days old
    users          [{id, name, admin, owner, active, system, local_only}] —
                    `config/auth/list`, an admin command; unavailable when
                    the token cannot run it (checks/security.py)
    exposure       {entity_id: {assistant: bool}} — what Home Assistant
                    exposes to which voice assistant, explicitly
    posture        this add-on's own options that change what it may do
    ip_bans        [{ip, banned_at}] from /config/ip_bans.yaml — an absent
                    file is an empty list, an unparsable one unavailable
    closures       how much of each hour of the week each door, window,
                    lock and cover is normally open, as `panel/closures.py`
                    last measured it. Unavailable until the first nightly
                    pass, the same real state a fresh install has
    baselines      what is normal here, per entity per hour of the week,
                    as `panel/baselines.py` last measured it. Unavailable
                    until the first nightly pass has run, which is a real
                    state on a fresh install and not an unusual house
    unavailable_since {entity_id: iso} — for the entities unavailable now
                    whose live stamp is under a day old, when the recorder
                    says the current stretch of being unavailable began
                    (a restart re-stamps `last_changed`). `{}` and available
                    when nothing needed asking
    rain           {"at", "source"} — when it last rained in the last two
                    days, off the weather entities' condition history and
                    any precipitation sensor (`baseline.last_rain`); `{}`
                    for no rain, None when the house has nothing to read
                    rain from. Not a key a check needs
    job_status     {entity_id: [history rows]} for the status entities
                    that say a job just finished (`chores.job_candidates`)
                    — `{}` and available when nothing has; unavailable
                    when the recorder would not answer
    thermal        how fast each room loses heat and how fast it gains it,
                    as `panel/thermal.py` last measured it, plus `recent`:
                    the last few hours of five-minute readings for those
                    rooms, the pipes it measured (`pipes`, no room) and
                    their outdoor reference. Unavailable with no
                    outdoor temperature sensor, which is not a fault: every
                    number in it is a difference from outside
    forecast       {hourly: [{t, temp, date, hm, hour}], unit, built_at} —
                    the weather's hourly forecast from the occasions read
                    (twice a day). Unavailable with no hourly forecast, or
                    one older than a day and a half
    actions        {actions, overrides, counts} — the last LOGBOOK_HOURS of
                    the logbook, with every state change filed under what
                    caused it. Unavailable when the logbook integration is
                    not installed, which is not the same as a quiet house
    templates      [{domains, config, entry_id | unique_id | object_id}] —
                    every template entity's definition, from the UI
                    helpers (`.storage/core.config_entries`) and the YAML
                    (`load_templates`); None when /config could not be
                    read. Not a key a check needs
    blueprints_dir /config/blueprints
    available      {key: bool} — which of the above were actually fetched
    errors         {key: "why not"}

Everything network-shaped is best effort and independently so: a recorder
that is busy costs the statistics checks one run, not the whole batch.
aiohttp and yaml are imported inside the functions that need them, so the
package stays importable without the add-on runtime.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import time
from typing import Any

from ._util import load_yaml_file, zha_devices

log = logging.getLogger("brain.checks")

CONFIG_DIR = os.environ.get("BRAIN_HA_CONFIG_DIR", "/config")
# The two domains Core keeps traces for (`trace.websocket_api.TRACE_DOMAINS`).
TRACE_DOMAINS = ("automation", "script")
SUPERVISOR_API = os.environ.get("BRAIN_SUPERVISOR_API", "http://supervisor")
RECORDER_DB = os.environ.get(
    "BRAIN_RECORDER_DB", os.path.join(CONFIG_DIR, "home-assistant_v2.db"))
STATS_DAYS = 7
# How much of an appliance's recent draw a checks pass fetches. Long
# enough that a wash finished before breakfast is still visible at
# lunchtime, short enough to be a handful of rows per sensor.
APPLIANCE_HOURS = 14
THERMAL_HOURS = 4
# How old the stored hourly forecast may be and still be read as tonight's.
FORECAST_FRESH_S = 36 * 3600
BATTERY_DAYS = 60
# Statistics are one WebSocket call per batch; keep a batch to what the
# recorder answers comfortably on a Pi.
STATS_BATCH = 150
# How far back the action miner looks. A day plus a margin: the window
# has to cover the gap between two checks passes on the default interval
# without ever becoming "fetch a month of logbook every time".
LOGBOOK_HOURS = 26
# One /info request per installed add-on. They are local and cheap, and
# the cap is only there so a pathological install cannot make a checks
# pass unbounded.
MAX_ADDON_INFO = 40
# The history probe: how far back it asks, how many entities, and how long
# after a change before it is asked about (the recorder commits in
# seconds; half an hour is never the recorder merely being slow).
HISTORY_PROBE_HOURS = 96
# When each failing config entry was first seen failing, across passes and
# restarts (Core records no such time).
ENTRY_FAILING_FILE = os.environ.get("BRAIN_ENTRY_FAILING_FILE",
                                    "/data/entry-failing.json")
# When each registered Bluetooth device was first heard faintly, across
# passes and restarts (`network.stamp_faint`).
BLUETOOTH_FAINT_FILE = os.environ.get("BRAIN_BLUETOOTH_FAINT_FILE",
                                      "/data/bluetooth-faint.json")
# Z-Wave nodes asked about in one pass, at most.
ZWAVE_NODES_MAX = 120
HISTORY_PROBE_MAX = 12
HISTORY_PROBE_SETTLE_S = 1800


# ---------------------------------------------------------------------------
# Config files — with Home Assistant's own tags tolerated
# ---------------------------------------------------------------------------

# `load_yaml_file` lives in `_util` so `security` can read the login-ban
# file without importing this module back; it is re-exported here because
# every reader and test already asks this module for it.


def load_configs(config_dir: str = CONFIG_DIR) -> dict:
    """automations / scripts / scenes from their conventional files."""
    out: dict[str, Any] = {}
    auto = load_yaml_file(os.path.join(config_dir, "automations.yaml"))
    out["automations"] = auto if isinstance(auto, list) else None
    scripts = load_yaml_file(os.path.join(config_dir, "scripts.yaml"))
    out["scripts"] = scripts if isinstance(scripts, dict) else None
    scenes = load_yaml_file(os.path.join(config_dir, "scenes.yaml"))
    out["scenes"] = scenes if isinstance(scenes, list) else None
    return out


# How many of the journal's newest snapshots of the two files are read at
# most. How far back is the journal's own retention
# (`automation_writer.JOURNAL_DAYS`): a line older than that has had its
# copy pruned.
DEFINITION_CHANGE_MAX = 40


def _definitions(data, file: str) -> dict[str, Any]:
    """`{trace key: config}` from one parse of automations.yaml or
    scripts.yaml, keyed the way Core keys the runs (`automation.<id>`,
    `script.<key>`)."""
    out: dict[str, Any] = {}
    if file == "automations.yaml" and isinstance(data, list):
        for cfg in data:
            if isinstance(cfg, dict) and cfg.get("id") not in (None, ""):
                out[f"automation.{cfg['id']}"] = cfg
    elif file == "scripts.yaml" and isinstance(data, dict):
        for key, cfg in data.items():
            out[f"script.{key}"] = cfg
    return out


def definition_changes(cfg: dict, now: float, *, index_path: str | None = None,
                       snap_dir: str | None = None) -> dict[str, float]:
    """`{trace key: epoch}`: when each automation or script was last seen to
    have a different definition from the one in its file now.

    Read off brAIn's own edit journal (`automation_writer.INDEX`, which both
    the panel's writes and the edit-snapshot hook append to, each with a
    copy of the file as it was BEFORE the edit): a journal line whose copy
    holds a different definition for a key than the file holds now means the
    definition changed at or after that line. The newest such line per key
    is the answer, which is a lower bound and never later than the change,
    so a run it discounts really did run on the old definition. A key the
    journal never saw change is absent: an edit nothing recorded is not
    guessed at, and neither is a line whose copy is gone or unreadable.
    Never raises; an unreadable journal is an empty map.
    """
    import json

    try:
        import automation_writer  # noqa: PLC0415 — panel-local
        index_path = index_path or str(automation_writer.INDEX)
        snap_dir = snap_dir or str(automation_writer.SNAP_DIR)
        days = automation_writer.JOURNAL_DAYS
    except Exception:  # noqa: BLE001 — a dev checkout may lack it
        return {}
    if days <= 0:
        return {}
    current = {**_definitions(cfg.get("automations"), "automations.yaml"),
               **_definitions(cfg.get("scripts"), "scripts.yaml")}
    if not current:
        return {}
    cutoff = now - days * 86400
    lines: list[dict] = []
    try:
        with open(index_path, encoding="utf-8") as fh:
            for raw in fh:
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or not entry.get("snapshot"):
                    continue
                name = os.path.basename(str(entry.get("path") or ""))
                if name not in ("automations.yaml", "scripts.yaml"):
                    continue
                try:
                    ts = float(entry.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if ts >= cutoff:
                    lines.append({"ts": ts, "file": name,
                                  "snapshot": str(entry["snapshot"])})
    except OSError:
        return {}
    lines.sort(key=lambda e: e["ts"])
    out: dict[str, float] = {}
    for entry in lines[-DEFINITION_CHANGE_MAX:]:
        raw = load_yaml_file(os.path.join(
            snap_dir, os.path.basename(entry["snapshot"])))
        # A copy the hook has pruned (or one that will not parse, or is not
        # the file's shape) says nothing about what changed: read as an
        # empty file it made every automation "changed" at that line, and
        # a broken one that rarely fires had its finding cleared.
        if not isinstance(raw, list if entry["file"] == "automations.yaml"
                          else dict):
            continue
        before = _definitions(raw, entry["file"])
        for key, now_cfg in current.items():
            if not key.startswith("automation." if entry["file"] ==
                                  "automations.yaml" else "script."):
                continue
            if before.get(key) != now_cfg:
                out[key] = max(out.get(key, 0.0), entry["ts"])
    return out


def load_recorder_filter(config_dir: str = CONFIG_DIR) -> dict:
    """The recorder's `include`/`exclude` blocks from `configuration.yaml`,
    as `{"include": {...}, "exclude": {...}}` — `{}` when there are none or
    the file cannot be read (`checks._util.recorder_excludes` then
    excludes nothing).

    `recorder: !include recorder.yaml` is the common way to keep a long
    exclude list, and `load_yaml_file` reads every tag as None, so that one
    include is followed here, one level, inside the config folder.
    """
    try:
        import yaml
    except ImportError:
        return {}
    path = os.path.join(config_dir, "configuration.yaml")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return {}

    class _Loader(yaml.SafeLoader):
        pass

    def _tag(loader, suffix, node):
        if suffix == "include" and isinstance(node, yaml.ScalarNode):
            return {"__include__": loader.construct_scalar(node)}
        return None

    _Loader.add_multi_constructor("!", _tag)
    try:
        cfg = yaml.load(text, Loader=_Loader)  # noqa: S506 — SafeLoader subclass
    except yaml.YAMLError:
        return {}
    block = cfg.get("recorder") if isinstance(cfg, dict) else None
    if isinstance(block, dict) and set(block) == {"__include__"}:
        name = str(block["__include__"] or "")
        root = os.path.realpath(config_dir)
        target = os.path.realpath(os.path.join(config_dir, name))
        block = (load_yaml_file(target)
                 if target.startswith(root + os.sep) else None)
    if not isinstance(block, dict):
        return {}
    return {key: block[key] for key in ("include", "exclude")
            if isinstance(block.get(key), dict)}


def load_recorder(config_dir: str = CONFIG_DIR) -> dict | None:
    """How big the recorder database is, and how long it is told to keep.

    ``purge_keep_days`` is None when ``configuration.yaml`` does not set
    it *here* — an ``!include``d recorder block reads as None, which is
    the honest answer: the check falls back to Home Assistant's own
    default rather than claiming the file said something it did not.
    A database that cannot be stat-ed (a custom ``db_url``, Postgres,
    MariaDB) is not a smaller database — it is a question this check
    cannot answer, so the whole key goes unavailable.
    """
    db_path = RECORDER_DB
    try:
        db_bytes = os.stat(db_path).st_size
    except OSError:
        return None
    keep = None
    cfg = load_yaml_file(os.path.join(config_dir, "configuration.yaml"))
    if isinstance(cfg, dict) and isinstance(cfg.get("recorder"), dict):
        value = cfg["recorder"].get("purge_keep_days")
        if isinstance(value, int):
            keep = value
    return {"db_bytes": db_bytes, "db_path": db_path,
            "purge_keep_days": keep}


# ---------------------------------------------------------------------------
# The live house
# ---------------------------------------------------------------------------


def energy_prefs(call: dict | None) -> dict | None:
    """The Energy dashboard's settings as `{"configured", "prefs"}`, or
    None when Core would not say. Core answers "No prefs" (not found) for
    a dashboard nobody set up — that is an answer, not a refusal."""
    if not isinstance(call, dict):
        return None
    if call.get("ok") and isinstance(call.get("result"), dict):
        return {"configured": True, "prefs": call["result"]}
    if "no prefs" in str(call.get("error") or "").lower():
        return {"configured": False, "prefs": {}}
    return None


# How long to wait for Core's first report of what Bluetooth hears. The
# subscription sends everything it currently knows at once.
BLUETOOTH_WAIT_S = 5.0


async def bluetooth_heard(session) -> dict[str, float] | None:
    """``{address: rssi}`` for every advertisement Core's Bluetooth stack
    holds, through `bluetooth/subscribe_advertisements` (the command
    Home Assistant's own Bluetooth panel uses): subscribe, take the first
    event's ``add`` list, close. None when Core refuses the command (an
    older Home Assistant) or says nothing in time — "could not look"."""
    import aiohttp

    import ha_data

    async def _run() -> dict[str, float] | None:
        async with session.ws_connect(ha_data.CORE_WS, heartbeat=20) as ws:
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    return None
                data = msg.json()
                kind = data.get("type")
                if kind == "auth_required":
                    await ws.send_json({"type": "auth",
                                        "access_token": ha_data.SUPERVISOR_TOKEN})
                elif kind == "auth_invalid":
                    return None
                elif kind == "auth_ok":
                    await ws.send_json({"id": 1,
                                        "type": "bluetooth/subscribe_advertisements"})
                elif kind == "result" and data.get("id") == 1:
                    if not data.get("success"):
                        return None
                elif kind == "event" and data.get("id") == 1:
                    event = data.get("event") or {}
                    out: dict[str, float] = {}
                    for row in event.get("add") or ():
                        if not isinstance(row, dict):
                            continue
                        addr = str(row.get("address") or "").lower()
                        rssi = row.get("rssi")
                        if addr and isinstance(rssi, (int, float)):
                            out[addr] = max(float(rssi), out.get(addr, -999.0))
                    return out
        return None

    try:
        return await asyncio.wait_for(_run(), timeout=BLUETOOTH_WAIT_S)
    except (asyncio.TimeoutError, OSError):
        return None


# Folders under /config never holding a configuration file a person
# wrote, and the one file nothing may read.
_YAML_SKIP_DIRS = frozenset({"custom_components", "deps", "www", "tts",
                             "backups", "node_modules", "media", "share"})
YAML_SCAN_MAX_FILES = 400
YAML_SCAN_MAX_BYTES = 4 * 1024 * 1024


def load_custom_components(config_dir: str = CONFIG_DIR) -> dict | None:
    """The custom integrations in /config/custom_components and which of
    them the YAML configuration mentions.

    ``{"integrations": [{domain, name, mtime, dependencies,
    after_dependencies}], "referenced": [domain, ...]}``. A domain is
    referenced when any YAML file a person keeps under /config (packages
    included, `secrets.yaml` never) has it as a key — `domain:` — or as a
    `platform:`. That is the cheap direction: a key that merely shares the
    name counts as a use, and costs a row nobody needed to read. None when
    the folder exists and cannot be read; an absent folder is an empty
    list, which is an answer."""
    import json as _json
    import re as _re
    root = os.path.join(config_dir, "custom_components")
    if not os.path.isdir(root):
        return {"integrations": [], "referenced": []}
    found = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return None
    for name in names:
        manifest = os.path.join(root, name, "manifest.json")
        if name.startswith((".", "_")) or not os.path.isfile(manifest):
            continue
        try:
            with open(manifest, "r", encoding="utf-8") as fh:
                data = _json.load(fh)
            mtime = os.path.getmtime(manifest)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        found.append({"domain": str(data.get("domain") or name),
                      "name": str(data.get("name") or name)[:80],
                      "mtime": mtime,
                      "dependencies": [str(d) for d in data.get("dependencies") or ()][:20],
                      "after_dependencies": [str(d) for d in
                                             data.get("after_dependencies") or ()][:20]})
    domains = {c["domain"] for c in found}
    referenced: set[str] = set()
    if domains:
        texts = []
        budget, count = YAML_SCAN_MAX_BYTES, 0
        for dirpath, dirnames, filenames in os.walk(config_dir):
            rel = os.path.relpath(dirpath, config_dir)
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".")
                                 and not (rel == "." and d in _YAML_SKIP_DIRS))
            for fn in sorted(filenames):
                if not fn.endswith((".yaml", ".yml")) or fn == "secrets.yaml":
                    continue
                if count >= YAML_SCAN_MAX_FILES or budget <= 0:
                    break
                try:
                    with open(os.path.join(dirpath, fn), "r", encoding="utf-8",
                              errors="replace") as fh:
                        text = fh.read(budget)
                except OSError:
                    continue
                count += 1
                budget -= len(text)
                texts.append(text)
        blob = "\n".join(texts)
        for dom in domains:
            pat = (r"(?m)^\s*(?:-\s*)?(?:" + _re.escape(dom) + r"\s*:|platform\s*:"
                   r"\s*[\"']?" + _re.escape(dom) + r"[\"']?\s*(?:#.*)?$)")
            if _re.search(pat, blob):
                referenced.add(dom)
    return {"integrations": found, "referenced": sorted(referenced)}


# The domains a template entity can be written under, in the `template:`
# integration and in the legacy `platform: template` form.
TEMPLATE_DOMAINS = frozenset({
    "sensor", "binary_sensor", "switch", "light", "cover", "fan", "lock",
    "number", "select", "button", "image", "weather", "vacuum",
    "alarm_control_panel", "event", "update"})
_LEGACY_TEMPLATE_KEYS = {"sensors": ("sensor", "binary_sensor"),
                         "switches": ("switch",), "lights": ("light",),
                         "covers": ("cover",), "fans": ("fan",),
                         "vacuums": ("vacuum",)}


def _template_blocks(node, out: list, depth: int = 0,
                     block: bool = True) -> None:
    """Every template entity definition in one parsed YAML tree, appended
    to ``out`` as `load_templates` describes. Read by shape, never by file
    name: a `template:` block (a list of dicts keyed by domain), a file
    that IS such a list (`template: !include templates.yaml`), and the
    legacy `platform: template` entry with its `sensors:` mapping.
    ``block`` is whether a dict here may be a `template:` block: under that
    key, or an item of a file that is one list — never under another
    integration's key (`mqtt: sensor:` has the same shape)."""
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            _template_blocks(item, out, depth + 1, block)
        return
    if not isinstance(node, dict):
        return
    if str(node.get("platform") or "") == "template":
        for key, domains in _LEGACY_TEMPLATE_KEYS.items():
            confs = node.get(key)
            if not isinstance(confs, dict):
                continue
            for object_id, conf in confs.items():
                if isinstance(conf, dict):
                    out.append({"domains": list(domains),
                                "object_id": str(object_id),
                                "unique_id": str(conf.get("unique_id") or ""),
                                "config": conf})
        return
    entity_keys = [k for k in node if block and k in TEMPLATE_DOMAINS
                   and isinstance(node[k], list)
                   and any(isinstance(c, dict) and "platform" not in c
                           for c in node[k])]
    if entity_keys:
        prefix = str(node.get("unique_id") or "")
        for key in entity_keys:
            for conf in node[key]:
                if not isinstance(conf, dict) or "platform" in conf:
                    continue
                uid = str(conf.get("unique_id") or "")
                out.append({"domains": [key], "name": str(conf.get("name")
                                                          or ""),
                            "unique_id": f"{prefix}-{uid}" if prefix and uid
                            else uid,
                            "config": conf})
    for key, value in node.items():
        if key not in entity_keys and isinstance(value, (dict, list)):
            _template_blocks(value, out, depth + 1, key == "template")


def load_templates(config_dir: str = CONFIG_DIR) -> list[dict] | None:
    """The template entities the owner wrote, and what each one's
    definition says, so `dev.unavailable` can name what they READ.

    ``[{"domains", "config", and one or more of "entry_id" (a helper made
    in the UI, from `.storage/core.config_entries`), "unique_id", "name",
    "object_id" (the legacy form's key)}]``. Files only, no call: the YAML
    under /config the way `load_custom_components` walks it (never
    `secrets.yaml`, never a hidden or skipped folder), each parsed only
    when its text mentions a template. None when the folder cannot be
    read; which entity each definition is, is the check's to say from the
    registry."""
    import json as _json
    if not os.path.isdir(config_dir):
        return None
    out: list[dict] = []
    try:
        with open(os.path.join(config_dir, ".storage", "core.config_entries"),
                  "r", encoding="utf-8") as fh:
            entries = (_json.load(fh).get("data") or {}).get("entries") or []
        for entry in entries:
            if isinstance(entry, dict) and entry.get("domain") == "template":
                options = entry.get("options") or {}
                out.append({"entry_id": str(entry.get("entry_id") or ""),
                            "domains": [str(options.get("template_type")
                                            or "")],
                            "config": options})
    except (OSError, ValueError, AttributeError):
        # The UI helpers are one place a template lives; the YAML is read
        # below whatever happened here.
        pass
    budget, count = YAML_SCAN_MAX_BYTES, 0
    for dirpath, dirnames, filenames in os.walk(config_dir):
        rel = os.path.relpath(dirpath, config_dir)
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".")
                             and not (rel == "." and d in _YAML_SKIP_DIRS))
        for fn in sorted(filenames):
            if not fn.endswith((".yaml", ".yml")) or fn == "secrets.yaml":
                continue
            if count >= YAML_SCAN_MAX_FILES or budget <= 0:
                break
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    text = fh.read(budget)
            except OSError:
                continue
            count += 1
            budget -= len(text)
            if "template" not in text and "{{" not in text:
                continue
            data = load_yaml_file(path)
            # A file that is one list may be a `template: !include`d one.
            _template_blocks(data, out, 0, isinstance(data, list))
    return out

async def collect_rooms(now: float | None = None) -> dict:
    """The four keys a `House` needs to answer "what is in this room".

    `collect` fetches statistics, traces, a week of daily means and the
    Supervisor, which is minutes of work and exactly right for a checks
    pass — and completely wrong for somebody who has just typed *"design
    my evening for the living room"* and is watching a spinner. This is
    the states, the three registries and `scenes.yaml`, and nothing else.

    It is here rather than in the caller so there is one answer to what a
    snapshot's `states`/`entities`/`devices`/`areas` look like: a second
    assembly of the same four keys would be a `House` built two ways.
    """
    import aiohttp

    import ha_data

    now = time.time() if now is None else now
    snap: dict[str, Any] = {"now": now, "available": {}, "errors": {}}
    cfg = load_configs()
    snap["scenes"] = cfg["scenes"]
    snap["automations"] = cfg["automations"]
    async with aiohttp.ClientSession() as session:
        raw = await ha_data._rest_get(session, "/states", timeout=60)
        snap["states"] = {
            s["entity_id"]: {
                "state": s.get("state"),
                "attributes": s.get("attributes") or {},
            } for s in (raw or []) if isinstance(s, dict) and s.get("entity_id")}
        areas, devices, entities = await ha_data._ws_commands(session, [
            {"type": "config/area_registry/list"},
            {"type": "config/device_registry/list"},
            {"type": "config/entity_registry/list"},
        ])
        if entities is None:
            raise RuntimeError("the entity registry did not answer")
        snap["areas"] = areas or []
        snap["devices"] = devices or []
        snap["entities"] = entities or []
    snap["services"] = set()
    return snap


async def collect(now: float | None = None, *, look: bool = False) -> dict:
    """Fetch everything the checks read. Never raises.

    ``look``: the month's look at old statistics may be made here, which is
    up to a hundred questions to Home Assistant. The scheduled pass says yes
    and so does running that one check again; everybody else, a check
    somebody is waiting for most of all, reads what the last look found."""
    import aiohttp

    import actions
    import appliances
    import baselines
    import closures
    import ha_data
    import thermal

    now = time.time() if now is None else now
    snap: dict[str, Any] = {"now": now, "available": {}, "errors": {},
                            "core_failed": [],
                            "blueprints_dir": os.path.join(CONFIG_DIR, "blueprints")}

    def _mark(key: str, ok: bool, err: str = "", *, core: bool = False) -> None:
        # `core`: this read asked Home Assistant Core (or was derived from
        # one that did), so when it failed in a pass where Core itself did
        # not answer it is that one outage, said once on the report's
        # "Home Assistant did not answer" row (`reports.faults`) rather
        # than as a fault of its own. Files, brAIn's own stores and the
        # Supervisor leave it off: they fail on their own.
        snap["available"][key] = ok
        if err:
            snap["errors"][key] = err[:200]
        if core and not ok:
            snap["core_failed"].append(key)

    # Files first: they cost nothing and cannot time out.
    cfg = load_configs()
    for key in ("automations", "scripts", "scenes"):
        snap[key] = cfg[key]
    # What the house calls brAIn (⚙ › Personality): a rule that speaks in
    # the game under that name is a second voice (auto.second_responder).
    try:
        import personality
        snap["assistant_name"] = personality.assistant_name()
    except Exception:  # noqa: BLE001 — a name is a nicety; "brAIn" is matched anyway
        snap["assistant_name"] = ""
    _mark("automations", cfg["automations"] is not None,
          "" if cfg["automations"] is not None else "automations.yaml not readable")

    # When brAIn last saw each automation's definition change (#1939): a
    # run on the definition before it says nothing about the one now.
    snap["definition_changed"] = definition_changes(cfg, now)

    # What each template helper reads, so an unavailable one is said with
    # what it is built from (`devices._template_sources`). Best effort and
    # never marked: unread is "could not tell", which reads as before.
    try:
        snap["templates"] = load_templates()
    except Exception as exc:  # noqa: BLE001
        snap["templates"] = None
        log.debug("could not read the template definitions: %s", exc)

    custom = load_custom_components()
    snap["custom_components"] = custom or {}
    _mark("custom_components", custom is not None,
          "" if custom is not None else
          "the custom integrations folder could not be read")

    # Read, never built: the nightly pass in the panel measures the house and
    # this only picks up what it left. A checks pass that rebuilt it would
    # spend minutes of statistics queries every six hours to answer a
    # question whose answer changes over weeks.
    snap["baselines"] = baselines.load()
    _mark("baselines", bool(snap["baselines"].get("entities")),
          "" if snap["baselines"].get("entities") else
          "brAIn has not measured what is normal here yet — the first "
          "pass runs overnight")
    # The unit each thermometer really reports in, where the owner said it
    # is not Home Assistant's label (#2239, `House.read_state`).
    try:
        import corrections  # noqa: PLC0415
        snap["reads_unit"] = corrections.unit_rows(now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the units the household gave: %s", exc)

    async with aiohttp.ClientSession() as session:
        # The runs Core is holding right now, over the WebSocket — never
        # the `.storage/trace.saved_traces` file, which Core writes only
        # as it SHUTS DOWN: a pass reading it saw the house as of the
        # last restart, and nested every row one level deeper than the
        # checks looked. A Core that would not list them leaves the key
        # unavailable, so the three trace checks are skipped rather than
        # reporting a house where nothing has run.
        try:
            traces = await live_traces(session)
            snap["traces"] = traces or {}
            # The definition each newest failed run ran (#2040), so a
            # failure on a step rewritten since is not reported as today's.
            try:
                snap["run_configs"] = await run_configs(session, traces or {})
            except Exception as exc:  # noqa: BLE001 — best effort
                snap["run_configs"] = {}
                log.debug("could not read the failed runs' definitions: %s",
                          exc)
            _mark("traces", traces is not None,
                  "" if traces is not None else
                  "Home Assistant did not list its automation traces", core=True)
        except Exception as exc:  # noqa: BLE001 — every fetch is best effort
            snap["traces"] = {}
            _mark("traces", False, str(exc), core=True)

        try:
            raw = await ha_data._rest_get(session, "/states", timeout=60)
            snap["states"] = {
                s["entity_id"]: {
                    "state": s.get("state"),
                    "attributes": s.get("attributes") or {},
                    "last_changed": s.get("last_changed"),
                    "last_updated": s.get("last_updated"),
                    "last_reported": s.get("last_reported"),
                } for s in (raw or []) if isinstance(s, dict) and s.get("entity_id")}
            _mark("states", True)
        except Exception as exc:  # noqa: BLE001 — every fetch is best effort
            snap["states"] = {}
            _mark("states", False, str(exc), core=True)

        try:
            areas, devices, entities, labels, floors = await ha_data._ws_commands(
                session, [
                    {"type": "config/area_registry/list"},
                    {"type": "config/device_registry/list"},
                    {"type": "config/entity_registry/list"},
                    # Best effort: a label's NAME says "not in use"; its id
                    # is that name slugified, which the checks read when
                    # this list could not be had.
                    {"type": "config/label_registry/list"},
                    # Best effort too (a core before 2024.4 has no floors).
                    {"type": "config/floor_registry/list"},
                ])
            if entities is None:
                raise RuntimeError("entity registry did not answer")
            snap["areas"] = areas or []
            snap["devices"] = devices or []
            snap["entities"] = entities or []
            snap["labels"] = labels if isinstance(labels, list) else []
            snap["floors"] = floors if isinstance(floors, list) else []
            # An empty list is a house with none, or a list that could not
            # be read: a check that calls a label or floor missing asks
            # which (`auto.dead_target`).
            snap["labels_read"] = isinstance(labels, list)
            snap["floors_read"] = isinstance(floors, list)
            _mark("registry", True)
        except Exception as exc:  # noqa: BLE001
            snap["areas"], snap["devices"], snap["entities"] = [], [], []
            snap["labels"], snap["floors"] = [], []
            snap["labels_read"] = snap["floors_read"] = False
            _mark("registry", False, str(exc), core=True)

        try:
            raw = await ha_data._rest_get(session, "/services", timeout=30)
            services: set[str] = set()
            for svc in raw or []:
                domain = str(svc.get("domain") or "").lower()
                for name in (svc.get("services") or {}):
                    services.add(f"{domain}.{str(name).lower()}")
            snap["services"] = services
            _mark("services", bool(services),
                  "" if services else "no services listed", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["services"] = set()
            _mark("services", False, str(exc), core=True)

        # Statistics: daily min/max/mean for numeric sensors, and a longer
        # mean-only window for batteries. Two keys, two fetches, two try
        # blocks: they used to share one, so a battery window that failed
        # blanked the daily statistics beside it — and a command the
        # recorder REFUSED (`success: false`, which `_ws_commands` hands
        # back as None) was folded into `{}` and marked available, which
        # is "the recorder has no statistics for anything" and let
        # `clear_resolved` delete every `dev.frozen` and
        # `forecast.battery` row the previous pass had filed. The shape
        # of the answer is what says whether it was one: None is a
        # refusal, `{}` is a recorder with nothing to say.
        numeric, batteries = _stat_candidates(snap.get("states") or {})
        try:
            stats = await _fetch_stats(session, numeric, now, STATS_DAYS,
                                       ["mean", "min", "max"])
            snap["stats"] = stats or {}
            _mark("stats", stats is not None,
                  "" if stats is not None else
                  "the recorder did not answer for daily statistics", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["stats"] = {}
            _mark("stats", False, str(exc), core=True)

        try:
            battery = await _fetch_stats(session, batteries, now,
                                         BATTERY_DAYS, ["mean"])
            snap["battery_stats"] = battery or {}
            _mark("battery_stats", battery is not None,
                  "" if battery is not None else
                  "the recorder did not answer for battery statistics", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["battery_stats"] = {}
            _mark("battery_stats", False, str(exc), core=True)

        # Whether the history Core hands back is whole. Everything the
        # checks and the measurements read off a window assumes it is, and
        # on a real house it was not: the longer the window, the earlier
        # the data ended — and brAIn filed "silent since", "0 W all week"
        # and "frozen" off the hole. A handful of entities that changed
        # recently are asked for over a few days, and any whose history
        # stops before its own live last change is the recorder missing
        # rows (`ha_data.history_cutoffs`).
        try:
            # What the recorder leaves out on purpose is neither probed nor,
            # in `history_cut`, counted: no rows is its answer for those.
            snap["recorder_filter"] = load_recorder_filter()
            probe = await _history_probe(session, snap.get("states") or {},
                                         now, snap["recorder_filter"])
            snap["history_health"] = probe or {}
            _mark("history_health", probe is not None,
                  "" if probe is not None else
                  "Home Assistant did not answer the history probe", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["history_health"] = {}
            _mark("history_health", False, str(exc), core=True)

        # A house with no storage dashboards answers with an empty list
        # and that IS available; a Core that would not list them answers
        # None, and only the second may leave `org.dashboard_dead_ref`'s
        # rows alone rather than clearing them.
        try:
            boards = await _dashboards(session)
            snap["dashboards"] = boards or []
            _mark("dashboards", boards is not None,
                  "" if boards is not None else
                  "Home Assistant did not list its dashboards", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["dashboards"] = []
            _mark("dashboards", False, str(exc), core=True)

        try:
            zha = (await ha_data._ws_commands(session, [{"type": "zha/devices"}]))[0]
            snap["zha_devices"] = zha_devices(zha) if isinstance(zha, list) else []
            # ZHA not installed answers with an error, which _ws_commands
            # hands back as None — no ZHA is not an unhealthy ZHA.
            _mark("zha_devices", isinstance(zha, list),
                  "" if isinstance(zha, list) else "ZHA is not installed", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["zha_devices"] = []
            _mark("zha_devices", False, str(exc), core=True)

        # Every integration entry and whether it loaded. A Core that
        # would not answer leaves the key UNAVAILABLE rather than empty:
        # "no entry is failing" and "I could not ask" are different
        # claims, and only the first may clear a row.
        try:
            entries = (await ha_data._ws_commands(
                session, [{"type": "config_entries/get"}]))[0]
            snap["config_entries"] = entries if isinstance(entries, list) else []
            if isinstance(entries, list):
                _stamp_entries(snap["config_entries"], now)
            _mark("config_entries", isinstance(entries, list),
                  "" if isinstance(entries, list)
                  else "Home Assistant did not list its config entries", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["config_entries"] = []
            _mark("config_entries", False, str(exc), core=True)

        # Repairs Home Assistant raised, and the Energy dashboard's own
        # preferences — one round trip. "No prefs" is Core saying the
        # dashboard was never set up, which is an answer; any other
        # refusal is "I could not ask".
        try:
            rep, energy = await ha_data._ws_calls(session, [
                {"type": "repairs/list_issues"},
                {"type": "energy/get_prefs"}])
            issues = (rep.get("result") or {}).get("issues") \
                if rep.get("ok") and isinstance(rep.get("result"), dict) else None
            snap["repairs"] = issues if isinstance(issues, list) else []
            _mark("repairs", isinstance(issues, list),
                  "" if isinstance(issues, list)
                  else "Home Assistant did not list its repairs", core=True)
            snap["energy_prefs"] = energy_prefs(energy)
            _mark("energy_prefs", snap["energy_prefs"] is not None,
                  "" if snap["energy_prefs"] is not None
                  else "Home Assistant did not hand over the Energy "
                       "dashboard's settings", core=True)
            if snap["energy_prefs"] is None:
                snap["energy_prefs"] = {}
        except Exception as exc:  # noqa: BLE001
            snap["repairs"], snap["energy_prefs"] = [], {}
            _mark("repairs", False, str(exc), core=True)
            _mark("energy_prefs", False, str(exc), core=True)

        # Statistics nothing uses and meters whose history jumped: asked for
        # once a month, and read from the last look in between. With no last
        # look (or a clean-up since) there is nothing to read.
        import old_statistics  # noqa: PLC0415 — panel-local

        try:
            if not look:
                snap["old_statistics"] = old_statistics.load()
                if not snap["old_statistics"]["at"]:
                    raise RuntimeError("the next checks pass looks for them")
            elif (snap["available"].get("energy_prefs")
                    and snap["available"].get("states")):
                snap["old_statistics"] = await old_statistics.look(
                    session, snap, now)
            else:
                raise RuntimeError("the Energy dashboard's settings or the "
                                   "states were not read")
            _mark("old_statistics", True)
        except Exception as exc:  # noqa: BLE001
            snap["old_statistics"] = {}
            _mark("old_statistics", False, str(exc)
                  or "Home Assistant did not list its statistics", core=look)

        # What the Bluetooth adapters and proxies hear, only where
        # Bluetooth is set up: a house without it is answered by the
        # check's own `absent`, not by a refusal.
        try:
            if any(isinstance(e, dict) and e.get("domain") == "bluetooth"
                   for e in snap.get("config_entries") or ()):
                heard = await bluetooth_heard(session)
            else:
                heard = {}
            snap["bluetooth"] = {"rssi": heard or {}}
            if heard is not None:
                snap["bluetooth"]["faint_since"] = _stamp_bluetooth(snap, heard, now)
            _mark("bluetooth", heard is not None,
                  "" if heard is not None else
                  "Home Assistant did not share what its Bluetooth "
                  "receivers hear (a newer Home Assistant does)", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["bluetooth"] = {"rssi": {}}
            _mark("bluetooth", False, str(exc), core=True)

        # Two days of the faint Bluetooth devices, for `net.bluetooth_faint`:
        # a faint number on a device whose readings all arrive is not a card.
        try:
            if not snap["available"].get("registry"):
                raise RuntimeError("the registry was not read")
            bh = await _bluetooth_history(session, snap, now)
            snap["bluetooth_history"] = bh or {}
            _mark("bluetooth_history", bh is not None,
                  "" if bh is not None else
                  "the recorder did not answer for the Bluetooth history", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["bluetooth_history"] = {}
            _mark("bluetooth_history", False, str(exc), core=True)

        # The Z-Wave mesh as Z-Wave JS sees it: each node's status and
        # statistics, which carry a "last seen" a restart does not reset.
        try:
            nodes = await _zwave_nodes(session, snap.get("devices") or [])
            snap["zwave_nodes"] = nodes or {}
            _mark("zwave_nodes", nodes is not None,
                  "" if nodes is not None else
                  "Z-Wave JS did not answer for its nodes", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["zwave_nodes"] = {}
            _mark("zwave_nodes", False, str(exc), core=True)

        # A week of the Wi-Fi clients and their devices, for the drops a
        # single instant cannot show. Only once the registry is in hand:
        # which entities to ask about is read off it.
        try:
            if not snap["available"].get("registry"):
                raise RuntimeError("the registry was not read")
            wifi = await _wifi_history(session, snap, now)
            snap["wifi_history"] = wifi or {}
            _mark("wifi_history", wifi is not None,
                  "" if wifi is not None else
                  "the recorder did not answer for the Wi-Fi history", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["wifi_history"] = {}
            _mark("wifi_history", False, str(exc), core=True)

        # Two days of the plugged-in Zigbee devices, for `net.zigbee_weak`:
        # a weak number on a router that has not dropped out is not a card.
        try:
            if not snap["available"].get("registry"):
                raise RuntimeError("the registry was not read")
            zb = await _zigbee_history(session, snap, now)
            snap["zigbee_history"] = zb or {}
            _mark("zigbee_history", zb is not None,
                  "" if zb is not None else
                  "the recorder did not answer for the Zigbee history", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["zigbee_history"] = {}
            _mark("zigbee_history", False, str(exc), core=True)

        # Core's own log, folded into what repeats.
        try:
            logs = await _core_log(session, now)
            snap["core_log"] = logs or {}
            _mark("core_log", logs is not None,
                  "" if logs is not None else
                  "the Supervisor did not hand over Home Assistant's log")
        except Exception as exc:  # noqa: BLE001
            snap["core_log"] = {}
            _mark("core_log", False, str(exc))

        sup = await _supervisor(session)
        snap["supervisor"] = sup
        # The Supervisor is four independent questions and one key. It is
        # available when it answered the two that carry every check —
        # backups and add-ons; `host` alone failing costs sys.disk_space
        # its floor, which it tests for itself.
        _mark("supervisor", sup.get("backups") is not None
              and sup.get("addons") is not None,
              sup.get("error") or "")

        # The appliance shapes are read from the nightly store, but what
        # each one is doing *now* is a live question, so this is the one
        # measurement the checks pass fetches for itself — and it is
        # cheap by construction: a handful of profiled sensors over a few
        # hours, never the whole house over a month.
        shapes: dict = {}
        try:
            shapes = appliances.load()
            live = {}
            ids = sorted(shapes.get("entities") or {})
            if ids:
                start = dt.datetime.fromtimestamp(
                    now - APPLIANCE_HOURS * 3600, tz=dt.timezone.utc)
                live = await appliances.fetch(session, ids, start)
                if live is None:
                    # The recorder refused every batch: what each machine
                    # is doing now is unknown, which is not "idle".
                    raise RuntimeError(
                        "the recorder did not answer for the appliance sensors")
            snap["appliances"] = {"entities": shapes.get("entities") or {},
                                  "built_at": shapes.get("built_at", 0),
                                  "recent": live}
            # Measured, with or without a machine found: a pass that found
            # none is an answer, and clears the row of one that left.
            measured = bool(ids or shapes.get("built_at"))
            _mark("appliances", measured,
                  "" if measured else
                  "brAIn has not measured any appliances here yet — the "
                  "first pass runs overnight, and it needs a power sensor "
                  "on one")
        except Exception as exc:  # noqa: BLE001
            # The SHAPES stay when only the live read failed: which sensors
            # are cycling machines is a fact of the nightly store, and the
            # band checks read it to stand down for them (`checks/baseline
            # .not_a_house_reading`). The key is still unavailable, so the
            # chore check that needs "now" is skipped, never run blind.
            snap["appliances"] = {
                "entities": (shapes.get("entities") or {})
                if isinstance(shapes, dict) else {},
                "built_at": (shapes.get("built_at", 0)
                             if isinstance(shapes, dict) else 0),
                "recent": {}}
            _mark("appliances", False, str(exc), core=True)

        # A device offline across a restart: Core re-stamps every entity
        # when it starts, so how long one has really been unavailable is
        # the recorder's to say. Asked only about the unavailable entities
        # that look younger than a day.
        try:
            gone = await _unavailable_history(
                session, snap.get("states") or {}, now)
            snap["unavailable_since"] = gone or {}
            _mark("unavailable_since", gone is not None,
                  "" if gone is not None else
                  "the recorder did not answer for unavailable entities", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["unavailable_since"] = {}
            _mark("unavailable_since", False, str(exc), core=True)

        # When it last rained, off the house's own weather entities and
        # precipitation sensors (`baseline.last_rain`): a soil reading high
        # after rain is the rain. None when the house has none, which
        # leaves every reading judged as before.
        try:
            snap["rain"] = await _rain_history(
                session, snap.get("states") or {}, now)
        except Exception as exc:  # noqa: BLE001 — no rain read is no rain said
            snap["rain"] = None
            log.debug("could not read recent rain: %s", exc)

        # A device whose integration says in words that its job ended (a
        # 3D printer's print status, a washer's operation state) and has
        # no power sensor to profile. Asked only about the status entities
        # that say "finished" right now, so a house with nothing just
        # finished costs no request at all.
        try:
            jobs = await _job_history(session, snap.get("states") or {}, now)
            snap["job_status"] = jobs or {}
            _mark("job_status", jobs is not None,
                  "" if jobs is not None else
                  "the recorder did not answer for the job status history", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["job_status"] = {}
            _mark("job_status", False, str(exc), core=True)

        # The nightly store says how each room behaves; whether one is
        # cooling faster than it can is a live question, so this is the
        # second measurement the checks pass fetches for itself. Cheap
        # by the same construction as the appliance one: the rooms that
        # already have a model, over a few hours.
        try:
            model = thermal.settle_rooms(
                thermal.load(), snap.get("states") or {},
                {"areas": snap.get("areas"), "entities": snap.get("entities"),
                 "devices": snap.get("devices")})
            rooms = sorted({**(model.get("rooms") or {}),
                            **(model.get("pipes") or {})})
            recent = {}
            if rooms and model.get("outdoor"):
                start = dt.datetime.fromtimestamp(
                    now - THERMAL_HOURS * 3600, tz=dt.timezone.utc)
                recent = await thermal.fetch_recent(
                    session, rooms + [model["outdoor"]], start)
            model["recent"] = recent
            snap["thermal"] = model
            _mark("thermal", bool(rooms),
                  "" if rooms else
                  (model.get("reason")
                   or "brAIn has not measured how this house holds its "
                      "heat yet — the first pass runs overnight"))
        except Exception as exc:  # noqa: BLE001
            snap["thermal"] = {"rooms": {}, "recent": {}, "built_at": 0}
            _mark("thermal", False, str(exc), core=True)

        # A freezer or a fridge past its line right now: how long it has been
        # is a live question too (`safety.food_warm`). Nothing is asked while
        # they are all cold, and None is a recorder that did not answer.
        snap["food_series"] = {}
        try:
            from . import safety as _food  # noqa: PLC0415
            warm = _food.food_over(snap)
            if warm:
                snap["food_series"] = await appliances.fetch(
                    session, warm, dt.datetime.fromtimestamp(
                        now - _food.FOOD_WINDOW_S, tz=dt.timezone.utc))
        except Exception as exc:  # noqa: BLE001
            snap["food_series"] = None
            log.debug("could not read how long a freezer has been warm: %s",
                      exc)

        # The access steward's keys — users, what is exposed to which voice
        # assistant, this add-on's own posture and the login bans — each
        # its own attempt inside `security.collect`, which never raises.
        from . import security as _security
        await _security.collect(session, snap, _mark)

        try:
            mined = await actions.collect(
                session, now - LOGBOOK_HOURS * 3600, now,
                await _users(session))
            snap["actions"] = mined
            _mark("actions", mined["available"], mined.get("error") or "", core=True)
        except Exception as exc:  # noqa: BLE001
            snap["actions"] = {"available": False, "actions": [],
                               "overrides": [], "counts": {}}
            _mark("actions", False, str(exc), core=True)

    # Read, never built — the baselines' rule: the nightly pass measures and
    # a checks pass only picks up what it left.
    snap["closures"] = closures.load()
    _mark("closures", bool(snap["closures"].get("entities")),
          "" if snap["closures"].get("entities") else
          "brAIn has not measured what is normally open here yet — the "
          "first pass runs overnight")

    # The weather forecast hour by hour, as the occasions read last left it
    # (twice a day): read, never fetched here. Older than a day and a half
    # is not a forecast for tonight any more.
    try:
        import occasions  # noqa: PLC0415 — panel-local, a leaf
        told = occasions.load()
        hours = [r for r in told.get("hourly") or ()
                 if isinstance(r, dict) and float(r.get("t") or 0) >= now - 3600]
        fresh = now - float(told.get("built_at") or 0) < FORECAST_FRESH_S
        snap["forecast"] = {"hourly": hours if fresh else [],
                            "unit": str(told.get("unit") or "°C"),
                            "built_at": told.get("built_at") or 0}
        # The weather entity was there and not answering (a cloud forecast
        # during an internet outage): it was not asked, and that is said
        # here as a state, never as an error, so no fault row and no check
        # skipped — the frost check has nothing to look at (#1007).
        if fresh and told.get("weather_down"):
            snap["forecast"]["not_answering"] = str(told["weather_down"])
        # What the frost check already said this cold season (#2412).
        from . import thermal  # noqa: PLC0415 — the check owns the file
        snap["frost_told"] = thermal.frost_told()
        # A read that ran and was not refused is a read, even when this
        # house's weather gives no hours (a daily-only provider, or none at
        # all): the frost check then has nothing to look at, which is not a
        # failure to look. Only a read that is stale, never made, or that
        # the weather entity refused is reported.
        refused = str(((told.get("errors") or {}).get("weather")
                       if told.get("weather") else "") or "")
        # Down for a day is no longer an outage that clears: said as the
        # key being unavailable, so the house hears it (#1515).
        gone = occasions.down_too_long(told, now) if fresh else ""
        ok = fresh and not refused and not gone
        _mark("forecast", ok,
              "" if ok else gone or refused if fresh else
              "no weather forecast has been read in the last day and a half")
    except Exception as exc:  # noqa: BLE001
        snap["forecast"] = {"hourly": [], "unit": "°C", "built_at": 0}
        _mark("forecast", False, str(exc))

    # Read, never measured here: the scheduler's daily pass leaves it.
    import data_upkeep  # noqa: PLC0415 — panel-local, a leaf
    snap["brain_disk"] = data_upkeep.for_checks(now)
    _mark("brain_disk", snap["brain_disk"] is not None)


    # What the homeowner has said a rule has wrong about an entity —
    # `facts_store.exception_map()`, read once here so the checks stay
    # pure over the snapshot. Unreadable is an EMPTY map and a flag, never
    # a missing key: a check must go on filing when the store is down,
    # because a store that could not be read is not a homeowner saying
    # the row is wrong.
    try:
        import facts_store  # noqa: PLC0415
        snap["facts"] = facts_store.exception_map(now)
        _mark("facts", True, "")
    except Exception as exc:  # noqa: BLE001
        snap["facts"] = {}
        _mark("facts", False, f"the facts store could not be read: {exc}")
    # The rooms the household said nothing heats ("the loft is not
    # heated", a Wrong reason on a garage sensor), for the checks that
    # compare heated rooms (`thermal.said_unconditioned`), and the ones
    # said to be uninsulated, which only the frost row reads. Unreadable
    # is empty: every room with a thermostat is compared, as before.
    try:
        import facts_store  # noqa: PLC0415
        from . import thermal as _thermal_check  # noqa: PLC0415
        snap["unconditioned"] = _thermal_check.unconditioned_from(
            r for r in facts_store.export_rows()
            if not facts_store._expired(r, now))  # noqa: SLF001
    except Exception as exc:  # noqa: BLE001
        snap["unconditioned"] = {"areas": [], "entities": []}
        log.debug("could not read the unconditioned rooms: %s", exc)
    # The same rules by SCOPE (`corrections.scope_map`): a room's, a whole
    # check's, and the never-covered table `House.should_report` refuses
    # the wide ones with. Left OUT on failure rather than emptied, so
    # `House` falls back to the exception map above and nothing that was
    # standing down starts filing because of how this pass was built.
    try:
        import corrections  # noqa: PLC0415
        snap["corrections"] = corrections.scope_map(now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the scoped corrections: %s", exc)

    # What the household already answered about each entity, per check, off
    # the settled ledger: `House.answered_off` reads it before a card is made.
    try:
        import findings_store  # noqa: PLC0415
        snap["answers"] = findings_store.answered_checks()
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the settled answers: %s", exc)
    # The new devices already asked about (`registry.new_device`).
    from . import registry as _registry_check  # noqa: PLC0415
    snap["new_devices_told"] = _registry_check.new_devices_told()
    # The rows already filed, by check and entity, for a check whose text
    # holds the day a thing began (`safety.food_warm`, `reg.new_device`).
    try:
        import findings_store  # noqa: PLC0415
        cards: dict[str, dict[str, str]] = {}
        for f in findings_store.list_all():
            if f.get("entity_id") and f.get("status") != "ignored":
                cards.setdefault(str(f.get("source") or ""), {})[
                    str(f["entity_id"])] = str(f.get("text") or "")
        snap["cards"] = cards
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the rows already filed: %s", exc)
    # Each check's own record, counted from the endings' status
    # (`findings_store.scorecard`): `House.stand_down` reads it. Left out on
    # failure, which stands nothing down.
    try:
        import findings_store  # noqa: PLC0415
        snap["record"] = {str(r.get("source")): r
                          for r in findings_store.scorecard()
                          if isinstance(r, dict) and str(
                              r.get("source") or "").startswith("check:")}
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the checks' record: %s", exc)
    # Every device somebody said is finished with or broken, on whichever
    # card they said it (`House.answered_off`).
    try:
        import corrections  # noqa: PLC0415
        snap["faulty"] = corrections.known_faulty(now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the devices said to be finished: %s", exc)
    # Stricter: the sensors the owner said, about that sensor alone, are
    # broken (`House.said_broken`: the freeze check and the heat model).
    try:
        import corrections  # noqa: PLC0415
        snap["said_broken"] = corrections.sensor_said_broken(now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the sensors said to be broken: %s", exc)
    # The household's own words about each entity, from every correction
    # they gave (`corrections.owner_said_map`): a check's row about one
    # quotes them (`checks._cite_owner`, #1675). Left out on failure.
    try:
        import corrections  # noqa: PLC0415
        snap["owner_said"] = corrections.owner_said_map(now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read what the household said: %s", exc)
    # The automation errors the household explained on an overnight card
    # ("it only switches the light, the lamp stays powered"), by the
    # identity the overnight check remembers them under (`sre.explained`):
    # `auto.trace_error` reads them before filing the same error (1582).
    try:
        import findings_store  # noqa: PLC0415
        import sre  # noqa: PLC0415
        snap["explained_errors"] = sorted(sre.explained(
            sre.load(), findings_store.settled_listing(), now))
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the explained automation errors: %s", exc)

    # When the account's usage limit refused brAIn's runs (`journal.
    # refusals`): a brAIn automation failing then is the limit, already a
    # fault, and `auto.trace_error` does not file it again (#1669).
    try:
        import journal  # noqa: PLC0415
        snap["limit_refusals"] = journal.refusals(now=now)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the usage-limit refusals: %s", exc)

    # What each entity IS (`world_model`): the readings whose fingerprint
    # still matches the registry this pass fetched. Read, never built —
    # the nightly pass reads the house and a checks pass picks up what it
    # left. Unreadable is an EMPTY map, which every reader answers with
    # today's word list: "I could not look" must not become a role.
    try:
        import world_model  # noqa: PLC0415
        snap["world"] = world_model.view(world_model.load(),
                                         world_model.candidates(snap))
        _mark("world", True, "")
    except Exception as exc:  # noqa: BLE001
        snap["world"] = {}
        _mark("world", False, f"the entity readings could not be read: {exc}")

    recorder = load_recorder()
    snap["recorder"] = recorder or {}
    _mark("recorder", recorder is not None,
          "" if recorder is not None else
          "the recorder database is not a file under /config "
          "(a remote database answers this question itself)")

    return snap


async def live_traces(session) -> dict[str, list] | None:
    """Every run Core is keeping a trace of, keyed the way Core keys them.

    `trace/list` for each of `TRACE_DOMAINS` in one round trip. Core
    answers with a flat list of each run's `short_dict` — `domain`,
    `item_id`, `run_id`, `state`, `script_execution`, `timestamp: {start,
    finish}`, `last_step`, and `error` only when there was one — across
    every automation or script it holds, and this files them under
    `f"{domain}.{item_id}"`: the bucket key `ActionTrace.key` itself uses.
    `item_id` is the automation's CONFIG id (its `unique_id`, which is
    the `id` attribute on its state), never its entity id — a UI-made
    automation's is a millisecond timestamp, so a lookup by entity id
    finds nothing on exactly the automations people build most.

    Two kinds of row are dropped here rather than in every check. A run
    still `running` has no `script_execution` yet, so it is not a verdict
    about anything. And a `not_triggered` row (Core keeps those in their
    own bucket since triggers learned to say why they did NOT fire) is a
    change the trigger looked at and declined — not a run at all, and
    counting one as a run would let a busy motion sensor fill
    `condition_never_passes`' window with things that never reached the
    condition.

    None when either domain was refused: "I could not ask" may not read
    as "nothing has run".
    """
    import ha_data

    answers = await ha_data._ws_commands(session, [
        {"type": "trace/list", "domain": domain} for domain in TRACE_DOMAINS])
    if len(answers) != len(TRACE_DOMAINS) or not all(
            isinstance(rows, list) for rows in answers):
        return None
    out: dict[str, list] = {}
    for domain, rows in zip(TRACE_DOMAINS, answers):
        for row in rows:
            if not isinstance(row, dict) or row.get("not_triggered"):
                continue
            if row.get("state") == "running":
                continue
            item = row.get("item_id")
            if item is None or str(item) in ("", "None"):
                # An automation with no `id:` is traced under the key
                # "automation.None" — every one of them in one bucket, so
                # none of those runs belongs to anything we can name.
                continue
            out.setdefault(f"{row.get('domain') or domain}.{item}",
                           []).append(row)
    for rows in out.values():
        rows.sort(key=lambda r: str((r.get("timestamp") or {}).get("start")
                                    or ""))
    return out


# How many failed runs' own definitions one pass asks Core for at most
# (`run_configs`): one `trace/get` each, in the same round trip.
RUN_CONFIG_MAX = 40


async def run_configs(session, traces: dict) -> dict[str, dict]:
    """`{trace key: {"run_id", "config"}}`: the definition the newest
    FINISHED run of each automation or script actually ran, for those whose
    newest run ended in an error (#2040).

    `trace/list` carries no config; `trace/get` does (`BaseTrace.
    as_extended_dict`'s `config`, the raw definition the run started with).
    It is what tells a failure on the step as it is now from a failure on a
    step that has since been rewritten — by Home Assistant's own editor too,
    which brAIn's edit journal never sees. Best effort: a run Core would not
    hand back is absent, and absent judges nothing (`automations.
    _step_changed_since`).
    """
    import ha_data

    wanted: list[tuple[str, dict]] = []
    for key, rows in (traces or {}).items():
        done = [r for r in rows or [] if isinstance(r, dict)
                and r.get("state") != "running" and r.get("run_id")]
        if not done:
            continue
        last = max(done, key=lambda r: str(
            (r.get("timestamp") or {}).get("finish")
            or (r.get("timestamp") or {}).get("start") or ""))
        if not (last.get("error")
                or last.get("script_execution") == "error"):
            continue
        domain, _, item = key.partition(".")
        wanted.append((key, {"type": "trace/get", "domain": domain,
                             "item_id": item,
                             "run_id": str(last["run_id"])}))
    wanted = wanted[:RUN_CONFIG_MAX]
    if not wanted:
        return {}
    answers = await ha_data._ws_commands(session, [c for _, c in wanted])
    out: dict[str, dict] = {}
    for (key, cmd), got in zip(wanted, answers):
        if isinstance(got, dict) and isinstance(got.get("config"), dict):
            out[key] = {"run_id": cmd["run_id"], "config": got["config"]}
    return out


async def _users(session) -> dict[str, str]:
    """{user_id: name}, so an action can say who rather than a uuid.

    Best effort on purpose: `config/auth/list` is an admin command and a
    token that cannot run it should cost the timeline the *names*, not the
    attribution. An unnamed person is still a person.
    """
    import ha_data
    try:
        rows = (await ha_data._ws_commands(session, [{"type": "config/auth/list"}]))[0]
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(rows, list):
        return {}
    return {str(r.get("id")): str(r.get("name") or "")
            for r in rows if isinstance(r, dict) and r.get("id")}


# ---------------------------------------------------------------------------
# The Supervisor's own view
# ---------------------------------------------------------------------------

async def _supervisor_get(session, path: str, timeout: int = 20) -> Any:
    """One Supervisor endpoint, unwrapped from its {result, data} envelope."""
    import aiohttp

    import ha_data

    async with session.get(
        f"{SUPERVISOR_API}{path}",
        headers={"Authorization": f"Bearer {ha_data.SUPERVISOR_TOKEN}"},
        timeout=aiohttp.ClientTimeout(total=timeout),
    ) as resp:
        resp.raise_for_status()
        body = await resp.json()
    return body.get("data") if isinstance(body, dict) else None


async def _supervisor(session) -> dict:
    """Backups, add-ons, the host and Core — best effort.

    Four endpoints, gathered rather than awaited in turn: they are
    independent, and a Supervisor that is busy restoring a backup should
    cost the pass one wait, not four.
    """
    paths = (("backups", "/backups"), ("addons", "/addons"),
             ("host", "/host/info"), ("core", "/core/info"))
    results = await asyncio.gather(
        *(_supervisor_get(session, path) for _, path in paths),
        return_exceptions=True)
    out: dict[str, Any] = {}
    errors: list[str] = []
    for (key, path), result in zip(paths, results):
        if isinstance(result, BaseException):
            out[key] = None
            errors.append(f"{path}: {str(result)[:80]}")
            continue
        if not isinstance(result, dict):
            # It answered, but not with the envelope this knows. That is
            # not "you have no backups" — it is another way of not having
            # been able to look, so the key stays None and the checks that
            # need it do not run.
            out[key] = None
            errors.append(f"{path}: unexpected response")
            continue
        if key == "backups":
            out[key] = result.get("backups") or []
        elif key == "addons":
            out[key] = result.get("addons") or []
        else:
            out[key] = result
    if out.get("addons"):
        out["addons"] = await _addon_details(session, out["addons"])
    if errors:
        out["error"] = "; ".join(errors)
    return out


async def _addon_details(session, addons: list) -> list:
    """Fold each add-on's own /info into its row.

    `boot` is the field that separates "somebody stopped this on purpose"
    from "this was meant to be running", and the list endpoint does not
    carry it. An add-on whose /info did not answer keeps its list row and
    no `boot`, which reads as "I could not look" rather than as a fault.
    """
    slugs = [str(a.get("slug")) for a in addons
             if isinstance(a, dict) and a.get("slug")][:MAX_ADDON_INFO]
    results = await asyncio.gather(
        *(_supervisor_get(session, f"/addons/{slug}/info", timeout=10)
          for slug in slugs),
        return_exceptions=True)
    info = {slug: r for slug, r in zip(slugs, results)
            if isinstance(r, dict)}
    out = []
    for row in addons:
        if not isinstance(row, dict):
            continue
        extra = info.get(str(row.get("slug") or ""))
        if extra:
            row = {**row, **{k: extra[k] for k in
                             ("boot", "state", "watchdog", "startup",
                              # What the access steward reads: an explicit
                              # False is protection mode off, and a row
                              # without the key is "I could not look".
                              "protected", "full_access", "docker_api",
                              "host_network",
                              # A need only Protection mode off grants
                              # (`security.UNPROTECTED_BY_DESIGN`).
                              "host_pid",
                              # The services it announces to Home Assistant
                              # (`discovery:` in its config) — which
                              # integration a stopped add-on leaves with
                              # nothing to talk to (`audit.needed_stopped`).
                              "discovery")
                             if k in extra}}
        out.append(row)
    return out


def probe_candidates(states: dict, now: float,
                     cap: int = HISTORY_PROBE_MAX) -> list[str]:
    """Which entities the history probe asks about: real devices whose
    live state changed inside the probe window — long enough ago that the
    recorder has certainly committed it — newest first, then by id so
    two passes over the same house ask the same question."""
    from ._util import SOFTWARE_DOMAINS, domain_of, parse_ts
    picked: list[tuple[float, str]] = []
    oldest = now - (HISTORY_PROBE_HOURS - 6) * 3600
    newest = now - HISTORY_PROBE_SETTLE_S
    for eid, st in states.items():
        if domain_of(eid) in SOFTWARE_DOMAINS or not isinstance(st, dict):
            continue
        if st.get("state") in ("unavailable", "unknown", None):
            continue
        changed = parse_ts(st.get("last_changed"))
        if changed is None or not oldest <= changed <= newest:
            continue
        picked.append((changed, eid))
    picked.sort(key=lambda p: (-p[0], p[1]))
    return [eid for _changed, eid in picked[:cap]]


async def _job_history(session, states: dict, now: float) -> dict | None:
    """`{entity_id: [history rows]}` for the status entities that say a job
    just finished (`chores.job_candidates`), or None when Core would not
    answer. Nothing to ask is `{}` and costs no request.

    Bounded twice: at most `chores.JOB_FETCH_MAX` entities, and a window
    an hour longer than the stale floor — long enough that the state the
    finish came OUT of is the window's start state, short enough that a
    status entity is a handful of rows.
    """
    import ha_data

    from . import chores

    ids = chores.job_candidates(states, now)
    if not ids:
        return {}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(hours=chores.STALE_HOURS + 1)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=30,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    if not isinstance(raw, list):
        return None
    got = ha_data.series_by_entity(raw)
    return {eid: got.get(eid) or [] for eid in ids}


async def _unavailable_history(session, states: dict,
                               now: float) -> dict | None:
    """`{entity_id: iso stamp}` — when each young-looking unavailable
    entity's current stretch of being unavailable began, read off the
    recorder (`devices.unavailable_candidates` / `unavailable_since`), or
    None when Core would not answer. Nothing to ask is `{}` and costs no
    request; an entity the recorder has no stretch for is left out, so the
    check reads its live stamp exactly as it did before."""
    import ha_data

    from . import devices

    ids = devices.unavailable_candidates(states, now)
    if not ids:
        return {}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(days=devices.UNAVAILABLE_HISTORY_DAYS)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=60,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    if not isinstance(raw, list):
        return None
    got = ha_data.series_by_entity(raw)
    out = {}
    for eid in ids:
        since = devices.unavailable_since(got.get(eid) or [])
        if since:
            out[eid] = since
    return out


async def _rain_history(session, states: dict, now: float) -> dict | None:
    """`baseline.last_rain` over the rain sources' last `AFTER_RAIN_H`
    hours. None when the house has no weather entity or precipitation
    sensor (nothing asked); the live states alone when the recorder does
    not answer."""
    import ha_data

    from . import baseline

    ids = baseline.rain_sources(states)
    if not ids:
        return None
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(hours=baseline.AFTER_RAIN_H)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=60,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    got = ha_data.series_by_entity(raw) if isinstance(raw, list) else {}
    return baseline.last_rain(got, states, now)


def _stamp_entries(entries: list, now: float,
                   path: str | None = None) -> None:
    """Stamp `failing_since` on failing entries off the ledger on disk, and
    write the ledger back. Never raises; a ledger that cannot be read is no
    ledger, one that cannot be written is the dev-checkout case (its parent
    does not exist) or a full disk, and either way the pass goes on."""
    import json

    from . import system
    path = path or ENTRY_FAILING_FILE
    ledger = None
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            ledger = {str(k): float(v) for k, v in raw.items()
                      if isinstance(v, (int, float))}
    except FileNotFoundError:
        ledger = None
    except Exception as exc:  # noqa: BLE001
        log.debug("entry ledger unread: %s", exc)
        ledger = None
    new = system.stamp_failing(entries, ledger, now)
    if new == ledger:
        return
    if not os.path.isdir(os.path.dirname(path) or "."):
        return
    try:
        import atomic_write
        atomic_write.write_json(path, new)
    except Exception as exc:  # noqa: BLE001
        log.debug("entry ledger unwritten: %s", exc)


async def _zwave_nodes(session, devices: list) -> dict | None:
    """`{device_id: {status, statistics}}` for every Z-Wave JS device, or
    None when Core answered for none of them (Z-Wave JS's commands are
    missing on this Core, or it would not answer). `{}` with nothing to ask."""
    import ha_data

    ids = sorted(str(d["id"]) for d in devices
                 if isinstance(d, dict) and d.get("id")
                 and not d.get("disabled_by")
                 and any(isinstance(i, (list, tuple)) and len(i) == 2
                         and i[0] == "zwave_js"
                         for i in d.get("identifiers") or ()))[:ZWAVE_NODES_MAX]
    if not ids:
        return {}
    commands = []
    for dev_id in ids:
        commands.append({"type": "zwave_js/node_status", "device_id": dev_id})
        commands.append({"type": "zwave_js/node_statistics", "device_id": dev_id})
    answers = await ha_data._ws_calls(session, commands)
    out: dict = {}
    for i, dev_id in enumerate(ids):
        status, stats = answers[2 * i], answers[2 * i + 1]
        node = {"status": status.get("result") if status.get("ok") else None,
                "statistics": stats.get("result") if stats.get("ok") else None}
        if isinstance(node["status"], dict) or isinstance(node["statistics"], dict):
            out[dev_id] = node
    return out or None


async def _wifi_history(session, snap: dict, now: float) -> dict | None:
    """A week of the UniFi clients (`network.wifi_history_candidates`), or
    None when the recorder would not answer. Nothing to ask costs nothing."""
    import ha_data

    from . import network
    cands = network.wifi_history_candidates(snap)
    ids = sorted({c["tracker"] for c in cands} | {c["probe"] for c in cands})
    if not ids:
        return {"days": network.FLAP_DAYS, "entities": {}}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(days=network.FLAP_DAYS)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=60,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    if not isinstance(raw, list):
        return None
    got = ha_data.series_by_entity(raw)
    return {"days": network.FLAP_DAYS,
            "entities": {eid: got.get(eid) or [] for eid in ids}}


async def _bluetooth_history(session, snap: dict, now: float) -> dict | None:
    """`BLUETOOTH_HISTORY_HOURS` of the Bluetooth devices heard near or
    under the floor (`network.bluetooth_history_candidates`), or None when
    the recorder would not answer. Nothing to ask costs nothing."""
    import ha_data

    from . import network
    ids = sorted(set(network.bluetooth_history_candidates(snap)))
    hours = network.BLUETOOTH_HISTORY_HOURS
    if not ids:
        return {"hours": hours, "entities": {}}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(hours=hours)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=60,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    if not isinstance(raw, list):
        return None
    got = ha_data.series_by_entity(raw)
    return {"hours": hours, "entities": {eid: got.get(eid) or [] for eid in ids}}


def _stamp_bluetooth(snap: dict, heard: dict, now: float,
                     path: str | None = None) -> dict:
    """`network.stamp_faint` off the ledger on disk, written back; the
    ledger is returned for the check. Never raises: a ledger that cannot be
    read is no ledger (every faint device starts now, so nothing is filed
    off one reading), one that cannot be written leaves the pass going on."""
    import json

    from . import network
    path = path or BLUETOOTH_FAINT_FILE
    ledger = None
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            ledger = {str(k): float(v) for k, v in raw.items()
                      if isinstance(v, (int, float))}
    except FileNotFoundError:
        ledger = None
    except Exception as exc:  # noqa: BLE001
        log.debug("bluetooth ledger unread: %s", exc)
        ledger = None
    new = network.stamp_faint(heard, network._bt_registered(snap), ledger, now)
    if new != ledger and os.path.isdir(os.path.dirname(path) or "."):
        try:
            import atomic_write
            atomic_write.write_json(path, new)
        except Exception as exc:  # noqa: BLE001
            log.debug("bluetooth ledger unwritten: %s", exc)
    return new


async def _zigbee_history(session, snap: dict, now: float) -> dict | None:
    """`ZIGBEE_DROPOUT_HOURS` of the plugged-in Zigbee devices
    (`network.zigbee_history_candidates`), or None when the recorder would
    not answer. Nothing to ask costs nothing."""
    import ha_data

    from . import network
    ids = sorted(set(network.zigbee_history_candidates(snap)))
    hours = network.ZIGBEE_DROPOUT_HOURS
    if not ids:
        return {"hours": hours, "entities": {}}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(hours=hours)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=60,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    if not isinstance(raw, list):
        return None
    got = ha_data.series_by_entity(raw)
    return {"hours": hours, "entities": {eid: got.get(eid) or [] for eid in ids}}


async def _core_log(session, now: float) -> dict | None:
    """Core's live log from the Supervisor, folded by
    `integrations.summarise_log`; None when it would not answer."""
    import aiohttp

    import ha_data

    from . import integrations
    from ._util import house_tz
    async with session.get(
            f"{SUPERVISOR_API}/core/logs",
            headers={"Authorization": f"Bearer {ha_data.SUPERVISOR_TOKEN}",
                     "Accept": "text/plain",
                     # The last lines, not the first: what the Supervisor
                     # sends with no range is not a day's worth.
                     "Range": f"entries=:-{integrations.LOG_MAX_LINES}:"},
            timeout=aiohttp.ClientTimeout(total=30)) as resp:
        if resp.status >= 400:
            return None
        text = await resp.text(errors="replace")
    return integrations.summarise_log(text[-8_000_000:], now, house_tz())


async def _history_probe(session, states: dict, now: float,
                         recorder_filter: dict | None = None) -> dict | None:
    """`{probed, cut: {eid: {history_ends, live_changed}}, hours}`, or None
    when Core would not answer — "I could not look" is not "it is whole".
    An entity the recorder excludes is not probed."""
    import ha_data

    from ._util import recorder_excludes
    ids = probe_candidates(
        {eid: st for eid, st in states.items()
         if not recorder_excludes(recorder_filter, eid)}, now)
    if not ids:
        return {"probed": 0, "cut": {}, "hours": HISTORY_PROBE_HOURS}
    end = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    start = end - dt.timedelta(hours=HISTORY_PROBE_HOURS)
    raw = await ha_data._rest_get(
        session, ha_data.history_path(start), timeout=60,
        params=ha_data.history_params(ids, end, minimal=True,
                                      no_attributes=True))
    if not isinstance(raw, list):
        return None
    cut = ha_data.history_cutoffs(ha_data.series_by_entity(raw), states, now)
    return {"probed": len(ids), "cut": cut, "hours": HISTORY_PROBE_HOURS}


def _stat_candidates(states: dict) -> tuple[list[str], list[str]]:
    numeric: list[str] = []
    batteries: list[str] = []
    for eid, st in states.items():
        if not eid.startswith("sensor."):
            continue
        attrs = st.get("attributes") or {}
        if attrs.get("state_class") != "measurement":
            continue
        if attrs.get("device_class") == "battery":
            batteries.append(eid)
        else:
            numeric.append(eid)
    return numeric, batteries


async def _fetch_stats(session, ids: list[str], now: float, days: int,
                       types: list[str]) -> dict | None:
    """Daily statistics for `ids`, keyed by id — or None when the recorder
    refused.

    The distinction is the whole point of the function. `_ws_commands`
    answers None for a command Core rejected and `{}` for one it answered
    with nothing, and a caller that reads both as "no rows" turns a
    recorder that is down into a house whose sensors are all fine. No
    ids is an empty answer, not a refusal: there was nothing to ask.
    """
    import ha_data

    if not ids:
        return {}
    start = dt.datetime.fromtimestamp(now - days * 86400, tz=dt.timezone.utc)
    out: dict[str, list] = {}
    answered = 0
    for i in range(0, len(ids), STATS_BATCH):
        batch = ids[i:i + STATS_BATCH]
        results = await ha_data._ws_commands(session, [{
            "type": "recorder/statistics_during_period",
            "start_time": start.isoformat(),
            "statistic_ids": batch,
            "period": "day",
            "types": types,
        }])
        rows_by_id = results[0] if results else None
        if not isinstance(rows_by_id, dict):
            continue
        answered += 1
        for sid, rows in rows_by_id.items():
            clean = []
            for row in rows or []:
                start_ts = row.get("start")
                if isinstance(start_ts, (int, float)):
                    start_ts = start_ts / 1000.0
                clean.append({"start": start_ts, "mean": row.get("mean"),
                              "min": row.get("min"), "max": row.get("max")})
            out[sid] = clean
    if answered == 0:
        return None
    return out


async def _dashboards(session) -> list[dict] | None:
    import ha_data

    listed = (await ha_data._ws_commands(session, [
        {"type": "lovelace/dashboards/list"}]))[0]
    if not isinstance(listed, list):
        # The list command itself was refused. An empty list is a house
        # with only the Overview, which is a different answer.
        return None
    targets: list[dict] = [{"url_path": None, "title": "Overview"}]
    for d in listed:
        if isinstance(d, dict) and d.get("mode") == "storage" and d.get("url_path"):
            targets.append({"url_path": d["url_path"],
                            "title": d.get("title") or d["url_path"]})
    commands = []
    for t in targets:
        cmd: dict[str, Any] = {"type": "lovelace/config", "force": False}
        if t["url_path"]:
            cmd["url_path"] = t["url_path"]
        commands.append(cmd)
    configs = await ha_data._ws_commands(session, commands)
    out = []
    for t, cfg in zip(targets, configs):
        # A YAML-mode or auto-generated dashboard answers with an error,
        # which _ws_commands hands back as None — nothing to check there.
        if isinstance(cfg, dict):
            out.append({"url_path": t["url_path"] or "lovelace",
                        "title": t["title"], "config": cfg})
    await asyncio.sleep(0)
    return out
