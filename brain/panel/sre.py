"""The overnight health check — one explained finding per ROOT CAUSE.

Every device check reads one row and files one row: four sensors upstairs
go quiet and the Findings tab carries four "check its batteries" cards,
when the truth is one sentence — *your bedtime automation switches off the
only Zigbee router upstairs*. Nothing that reads one row can say that,
because the cause is the relation between rows: a log line, a mesh table
and an automation's action list, side by side.

So once a night (gated like every scheduled run) this reads three things
Home Assistant keeps and nothing in brAIn read:

  * the **system log** (`system_log/list`) — what Core and the
    integrations have been complaining about, with counts;
  * the **Zigbee mesh** (`zha/devices`: each device's type, link quality,
    signal, last seen and — where the integration publishes them — its
    neighbours), and skips cleanly on a house with no ZHA, because no
    Zigbee is not an unhealthy Zigbee;
  * **Z-Wave node statistics**, from the statistics sensors Z-Wave JS
    publishes (dropped commands, timeouts, round-trip time) and the node
    status sensors, where the house has enabled them;

and adds the one cross-reference a mesh needs: which automations switch
off a device that is a Zigbee router. Every one of those is a RECORD with
an id in a digest, and the run is asked to group them into causes.

**A cause must cite records by id, and the ids are checked in code
against the digest** (`parse_causes`): a cause citing none that exist is
dropped, an id that is not in the digest is dropped from the cause and
counted, and what reaches the Findings tab carries the cited records as
its evidence. That is the difference between a root cause and a story.

**A cause is one problem, about one thing.** A log record carries the
entities (and, by their own names, the devices) its message names, so a
cause about one sensor is filed under it; the cited records are grouped by
the problem they are evidence of (the Zigbee mesh is one, each Z-Wave node
is its own, a log line belongs to the device it names), and records about
another problem are taken off a cause, with the sentences about them,
rather than riding in its detail under a fix for something else. And a log
record says whether anything the owner wrote refers to the entity it names
(`referenced_by_you`, read off their YAML and the UI template helpers by
`read_user_text`): a fix telling them to edit a template over a record that
says nothing of theirs refers to it is replaced with one naming the
integration.

The text a cause is filed under is the one stable thing about it, so it
is reused by **anchor** (the first record the cause cites): the same
router being the cause tomorrow is the same finding, whatever words the
run chooses, rather than a new card every night. And only a pass that
RAN may clear: a night whose system log could not be read clears nothing,
and a cause anchored in the Zigbee mesh is kept on a night ZHA did not
answer — `clear_resolved`'s rule, one producer over.
"""
from __future__ import annotations

import hashlib
import json
import os
import re

import atomic_write
import house_words
import left_out
import numfmt
import prompt_kit
import textclip
from checks._util import spell_integration, zha_devices

STORE = os.environ.get("BRAIN_SRE_FILE", "/data/sre.json")
SOURCE = "sre"
SOURCE_TITLE = "Overnight health check"

SEVERITIES = ("info", "warning", "serious")
MAX_LOG_RECORDS = 40
MAX_ZHA_RECORDS = 120
MAX_ZWAVE_RECORDS = 80
MAX_AUTO_RECORDS = 30
MAX_CAUSES = 5
MAX_TITLE = 120
MAX_DETAIL = 500
MAX_FIX = 400
MAX_ANCHORS = 200
TIMEOUT_S = 480

# Below these a mesh device is worth a line in the digest even when it is
# not a router — the floor for "this one is struggling".
WEAK_LQI = 60
UNSEEN_HOURS = 6.0
# What makes a night worth a run at all. A clean log and a healthy mesh
# spend nothing, the brief's rule: the decision not to ask is arithmetic.
WARNING_COUNT = 5
LOG_LEVELS = ("CRITICAL", "ERROR", "WARNING")
_STAT_RE = re.compile(r"\.statistics_([A-Za-z]+)$")
# Letters AND digits, no underscore: a token or an id, never an entity id.
_TOKENISH = re.compile(r"\b(?=[A-Za-z\-]*\d)(?=[0-9\-]*[A-Za-z])"
                       r"[A-Za-z0-9\-]{24,}\b")


def _redact(text: str) -> str:
    """A log message is somebody else's text: strip anything token-shaped
    before it goes anywhere, and cap it."""
    from capture import redact
    text = redact(str(text or ""))
    return textclip.clip(_TOKENISH.sub("[redacted]", text), 240)


def _rid(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(parts).encode("utf-8", "replace"))
    return f"{prefix}:{digest.hexdigest()[:10]}"


# ---------------------------------------------------------------------------
# Gathering
# ---------------------------------------------------------------------------

async def collect(session) -> dict:
    """Everything the pass reads, each source its own attempt.

    `available` says which answered; a source that did not is "I could not
    look" for the rest of the pass, and its records are simply absent.
    """
    import ha_data
    from checks.snapshot import load_configs

    out: dict = {"available": {}, "errors": {}, "log": [], "zha": [],
                 "states": {}, "entities": [], "devices": [],
                 "automations": []}
    try:
        (log_rows, zha, entities, devices, areas,
         manifests) = await ha_data._ws_calls(
            session, [
                {"type": "system_log/list"},
                {"type": "zha/devices"},
                {"type": "config/entity_registry/list"},
                {"type": "config/device_registry/list"},
                {"type": "config/area_registry/list"},
                {"type": "manifest/list"},
            ])
    except Exception as exc:  # noqa: BLE001 — every source is best effort
        out["errors"]["ws"] = str(exc)[:200]
        for key in ("log", "zha", "registry"):
            out["available"][key] = False
        return out
    rows = log_rows.get("result") if log_rows.get("ok") else None
    out["available"]["log"] = isinstance(rows, list)
    out["log"] = rows if isinstance(rows, list) else []
    if not out["available"]["log"]:
        out["errors"]["log"] = str(log_rows.get("error") or "no answer")[:200]
    zrows = zha.get("result") if zha.get("ok") else None
    out["available"]["zha"] = isinstance(zrows, list)
    out["zha"] = zha_devices(zrows) if isinstance(zrows, list) else []
    erows = entities.get("result") if entities.get("ok") else None
    drows = devices.get("result") if devices.get("ok") else None
    out["available"]["registry"] = isinstance(erows, list)
    out["entities"] = erows if isinstance(erows, list) else []
    out["devices"] = drows if isinstance(drows, list) else []
    arows = areas.get("result") if areas.get("ok") else None
    out["areas"] = {str(a.get("area_id")): str(a.get("name") or "")
                    for a in arows or [] if isinstance(a, dict)}
    # Which loggers each integration declares: a library's logger
    # (`pywemo.…`) names no integration by itself. Every manifest, so a
    # finding names the integration the way a person sees it (#340).
    mrows = manifests.get("result") if manifests.get("ok") else None
    out["manifests"] = [m for m in mrows or [] if isinstance(m, dict)]
    # Each config entry's title, for an integration whose manifest has
    # no name of its own.
    try:
        [entries] = await ha_data._ws_calls(session, [
            {"type": "config_entries/get"},
        ])
        erows = entries.get("result") if entries.get("ok") else None
    except Exception as exc:  # noqa: BLE001 — names are a nicety
        out["errors"]["config_entries"] = str(exc)[:200]
        erows = None
    out["available"]["config_entries"] = isinstance(erows, list)
    out["config_entries"] = [e for e in erows or [] if isinstance(e, dict)]
    try:
        raw = await ha_data._rest_get(session, "/states", timeout=60)
        out["states"] = {s["entity_id"]: s for s in raw or []
                         if isinstance(s, dict) and s.get("entity_id")}
        out["available"]["states"] = True
    except Exception as exc:  # noqa: BLE001
        out["available"]["states"] = False
        out["errors"]["states"] = str(exc)[:200]
    # A media player that reads unavailable now: its own week of on, off
    # and unavailable, so a TV that leaves the network when it is switched
    # off is not filed as an integration failing (`sleeps_when_off`, #612).
    out["history"] = {}
    asleep = sorted(e for e, st in (out.get("states") or {}).items()
                    if str(e).startswith("media_player.")
                    and isinstance(st, dict)
                    and st.get("state") == "unavailable")[:MAX_SLEEP_CHECKS]
    if asleep:
        import datetime as dt

        import closures
        end = dt.datetime.now(dt.timezone.utc)
        try:
            got = await closures.fetch_history(
                session, asleep, end - dt.timedelta(hours=SLEEP_HISTORY_H), end)
        except Exception as exc:  # noqa: BLE001 — could not look holds nothing
            out["errors"]["history"] = str(exc)[:200]
            got = None
        out["available"]["history"] = got is not None
        out["history"] = got or {}
    cfg = load_configs()
    out["automations"] = cfg.get("automations") or []
    out["scripts"] = cfg.get("scripts") or {}
    out["scenes"] = cfg.get("scenes") or []
    # How often each automation, script and scene that calls an entity a
    # log line says was unavailable ran since that line first appeared:
    # the calls it made (`called_by`).
    try:
        out["caller_runs"] = await _caller_runs(session, out, ha_data)
    except Exception as exc:  # noqa: BLE001 — counts are best effort
        out["errors"]["caller_runs"] = str(exc)[:200]
        out["caller_runs"] = {}
    # What the owner wrote, read off the files Home Assistant loads them
    # from: a log line about an entity nothing of theirs refers to is the
    # integration's to answer for, not a template of theirs to edit.
    out["user_text"] = read_user_text()
    out["available"]["configs"] = out["user_text"] is not None
    # When the usage limit refused brAIn's runs (`journal.refusals`), so a
    # brAIn automation failing then is not handed to the run (#1669).
    try:
        import journal  # noqa: PLC0415
        out["limit_refusals"] = journal.refusals()
    except Exception as exc:  # noqa: BLE001 — none read holds nothing back
        out["errors"]["limit_refusals"] = str(exc)[:200]
    return out


def _brain_callers(collected: dict) -> set[str]:
    """``{"automation:<object id>", "script:<key>"}`` for every automation
    and script that calls one of brAIn's own actions."""
    from checks.automations import (  # noqa: PLC0415 — one reading
        brain_targets, calls_brain)
    targets = brain_targets(collected.get("entities") or (),
                            collected.get("config_entries") or ())
    by_uid = {str(e.get("unique_id") or ""): str(e.get("entity_id") or "")
              for e in collected.get("entities") or [] if isinstance(e, dict)
              and e.get("platform") == "automation"}
    out = set()
    for cfg in collected.get("automations") or []:
        if isinstance(cfg, dict) and calls_brain(cfg, targets):
            eid = by_uid.get(str(cfg.get("id") or ""), "")
            if eid.startswith("automation."):
                out.add("automation:" + eid.split(".", 1)[1])
    for key, cfg in (collected.get("scripts") or {}).items():
        if isinstance(cfg, dict) and calls_brain(cfg, targets):
            out.add(f"script:{key}")
    return out


def _limit_explains(rec: dict, callers: set[str], refusals: list,
                    now: float) -> bool:
    """Whether a log record is a brAIn automation failing while the usage
    limit refused brAIn's runs: its logger is that automation's, and a
    refusal was journaled within the window it was logged in."""
    m = _CALLER_LOGGER.match(str(rec.get("logger") or ""))
    if not m or f"{m.group(1)}:{m.group(2)}" not in callers or not refusals:
        return False
    # Only the limit's own refusal, read by the one classifier brAIn's
    # journal uses (`journal.outcome_of`): another failure in the same
    # automation is that failure, and it is handed over.
    import journal  # noqa: PLC0415
    if journal.outcome_of({"outcome": "error",
                           "error": str(rec.get("message") or "")}) \
            != "rate_limited":
        return False
    from checks.automations import LIMIT_SLACK_S  # noqa: PLC0415
    # Its LAST occurrence beside a refusal (brAIn's action was refused as
    # it ran): one logged after the window reset has none near it, and is
    # news.
    last = now - float(rec.get("last_hours_ago") or 0) * 3600
    return any(abs(last - float(t)) <= LIMIT_SLACK_S for t in refusals)


def _limit_names(recs: list[dict], friendly: dict) -> list[str]:
    """The automations and scripts behind ``recs`` (log records
    `_limit_explains` held), by the names a person knows them by."""
    out: list[str] = []
    for rec in recs:
        m = _CALLER_LOGGER.match(str(rec.get("logger") or ""))
        if not m:
            continue
        eid = f"{m.group(1)}.{m.group(2)}"
        name = str(friendly.get(eid) or "") or m.group(2).replace("_", " ")
        if name not in out:
            out.append(name)
    return out


# A call to an entity that is not there. Core's own sentence, from the
# service helper or from the automation or script that made the call.
_MISSING_RE = re.compile(
    r"Referenced (?:entities|devices|areas)?\s*(.+?) (?:are|is) missing or "
    r"not currently available", re.I)
# The logger an automation, script or scene logs its own failures under.
_CALLER_LOGGER = re.compile(
    r"^homeassistant\.components\.(automation|script|scene)\.([a-z0-9_]+)$")
CALLER_WINDOW_S = 48 * 3600


def _missing_targets(rows: list) -> set[str]:
    out: set[str] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        message = row.get("message")
        first = message[0] if isinstance(message, list) and message else message
        m = _MISSING_RE.search(str(first or ""))
        if m:
            out |= {x.group(1) for x in _ID_IN_TEXT.finditer(m.group(1))}
    return out


def _callers_of(target: str, collected: dict) -> list[tuple[str, str, str]]:
    """``[(entity id, kind, name)]`` — every automation, script and scene
    whose config names ``target``, as Home Assistant knows it."""
    states = collected.get("states") or {}

    def by_config_id(domain: str, cid) -> str:
        for eid, st in states.items():
            if (eid.startswith(domain + ".") and isinstance(st, dict)
                    and str((st.get("attributes") or {}).get("id")) == str(cid)):
                return eid
        return ""

    def name_of(eid: str, given) -> str:
        st = states.get(eid) or {}
        friendly = str((st.get("attributes") or {}).get("friendly_name") or "")
        return friendly or str(given or "") or eid.split(".", 1)[-1].replace("_", " ")

    out = []
    for item in collected.get("automations") or []:
        if isinstance(item, dict) and _refers(json.dumps(item), target):
            eid = by_config_id("automation", item.get("id"))
            out.append((eid, "automation", name_of(eid, item.get("alias"))))
    scripts = collected.get("scripts") or {}
    for key, item in (scripts.items() if isinstance(scripts, dict) else ()):
        if isinstance(item, dict) and _refers(json.dumps(item), target):
            eid = f"script.{key}"
            out.append((eid, "script", name_of(eid, item.get("alias"))))
    for item in collected.get("scenes") or []:
        if isinstance(item, dict) and _refers(json.dumps(item), target):
            eid = by_config_id("scene", item.get("id"))
            out.append((eid, "scene", name_of(eid, item.get("name"))))
    return out


async def _caller_runs(session, collected: dict, ha_data) -> dict:
    """``{entity id: runs}`` since the earliest missing-entity line, at most
    `CALLER_WINDOW_S` back, off the logbook: an automation's "triggered",
    a script's "started", a scene's activation — each run is one call."""
    import datetime as dt  # noqa: PLC0415
    targets = _missing_targets(collected.get("log") or [])
    callers = sorted({eid for t in targets for eid, _k, _n in
                      _callers_of(t, collected) if eid})
    if not callers:
        return {}
    firsts = [float(r.get("first_occurred") or r.get("timestamp") or 0)
              for r in collected.get("log") or [] if isinstance(r, dict)]
    import time as _time  # noqa: PLC0415
    now = _time.time()
    start = max(min([f for f in firsts if f] or [now]), now - CALLER_WINDOW_S)
    [answer] = await ha_data._ws_calls(session, [{
        "type": "logbook/get_events",
        "start_time": dt.datetime.fromtimestamp(start, dt.timezone.utc).isoformat(),
        "entity_ids": callers}])
    rows = answer.get("result") if answer.get("ok") else None
    runs: dict[str, int] = {}
    for row in rows if isinstance(rows, list) else []:
        eid = str((row or {}).get("entity_id") or "")
        if eid not in callers:
            continue
        message = str(row.get("message") or "")
        if eid.startswith("automation.") and not message.startswith("triggered"):
            continue
        if eid.startswith("script.") and not message.startswith("started"):
            continue
        runs[eid] = runs.get(eid, 0) + 1
    return runs


def gone_targets(message, known: set[str]) -> list[str]:
    """The entity ids a missing-entity line names that the house has in
    neither its states nor its registry (`known`): gone, not down."""
    m = _MISSING_RE.search(str(message or ""))
    if not m or not known:
        return []
    return sorted({i.group(1) for i in _ID_IN_TEXT.finditer(m.group(1))
                   if i.group(1) not in known})


def gone_name(eid: str) -> str:
    """"Hall plug" for `switch.hall_plug`: what to call a gone entity."""
    words = str(eid or "").split(".", 1)[-1].replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def called_by(rec: dict, collected: dict) -> list[dict]:
    """What made the failed calls a missing-entity log line counts, and how
    many each: the automation or script the line's own logger names (with
    the line's count), or else every one whose config names the entity
    (with its runs since the line first appeared, None where the logbook
    did not say)."""
    m = _CALLER_LOGGER.match(str(rec.get("logger") or ""))
    states = collected.get("states") or {}
    if m:
        eid = f"{m.group(1)}.{m.group(2)}"
        st = states.get(eid) or {}
        name = str((st.get("attributes") or {}).get("friendly_name") or "") \
            or m.group(2).replace("_", " ")
        return [{"name": name, "kind": m.group(1), "calls": rec["count"]}]
    runs = collected.get("caller_runs") or {}
    out, seen = [], set()
    for target in rec.get("entities") or []:
        for eid, kind, name in _callers_of(target, collected):
            key = eid or f"{kind}:{name}"
            if key in seen:
                continue
            seen.add(key)
            out.append({"name": name, "kind": kind,
                        "calls": runs.get(eid) if eid else None})
    return out[:8]


# Bounds on reading the owner's config: a house with a thousand package
# files is still read in a moment, and one that is not is asked about
# what it was possible to read rather than held up.
MAX_USER_FILES = 300
MAX_USER_BYTES = 4_000_000
_INCLUDE_DIR_RE = re.compile(r"!include_dir_\w+\s+['\"]?([^\s'\"#]+)")
_REFUSED_NAMES = frozenset({"secrets.yaml", "secrets.yml"})


def read_user_text(config_dir: str | None = None) -> str | None:
    """Everything the owner wrote that could refer to an entity, as one
    string, or None when the config folder cannot be read at all.

    The top-level YAML (never ``secrets.yaml``), ``packages/`` and every
    folder ``configuration.yaml`` names with ``!include_dir_*``, plus the
    options of the template helpers made in the UI (their templates live
    in ``.storage/core.config_entries``, not in any YAML). Read as text on
    purpose: whether an entity id appears anywhere the owner wrote is the
    whole question, and a structural parse misses what HA's tags hide.
    """
    from checks.snapshot import CONFIG_DIR  # noqa: PLC0415
    root = config_dir or CONFIG_DIR
    if not os.path.isdir(root):
        return None
    parts: list[str] = []
    budget = [MAX_USER_BYTES, MAX_USER_FILES]

    def take(path: str) -> None:
        if budget[0] <= 0 or budget[1] <= 0:
            return
        if os.path.basename(path).lower() in _REFUSED_NAMES:
            return
        if os.path.islink(path) or not os.path.isfile(path):
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read(budget[0])
        except OSError:
            return
        budget[0] -= len(text)
        budget[1] -= 1
        parts.append(text)

    def walk(folder: str) -> None:
        real_root = os.path.realpath(root)
        real = os.path.realpath(folder)
        if not real.startswith(real_root + os.sep) or not os.path.isdir(real):
            return
        for here, dirs, files in os.walk(real, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.endswith((".yaml", ".yml")) and not name.startswith("."):
                    take(os.path.join(here, name))

    try:
        top = sorted(os.listdir(root))
    except OSError:
        return None
    for name in top:
        if name.endswith((".yaml", ".yml")) and not name.startswith("."):
            take(os.path.join(root, name))
    walk(os.path.join(root, "packages"))
    try:
        with open(os.path.join(root, "configuration.yaml"), "r",
                  encoding="utf-8", errors="replace") as fh:
            for m in _INCLUDE_DIR_RE.finditer(fh.read()):
                rel = m.group(1)
                if (rel.startswith(("/", ".")) or ".." in rel.split("/")):
                    continue
                walk(os.path.join(root, rel))
    except OSError:
        # No configuration.yaml to read is fewer folders, not a failure:
        # the top-level files and packages above were still read.
        pass
    try:
        with open(os.path.join(root, ".storage", "core.config_entries"), "r",
                  encoding="utf-8") as fh:
            entries = (json.load(fh).get("data") or {}).get("entries") or []
        for entry in entries:
            if isinstance(entry, dict) and entry.get("domain") == "template":
                parts.append(json.dumps(entry.get("options") or {}))
    except (OSError, ValueError, AttributeError):
        # The UI helpers are one more place a reference could be; without
        # them the YAML read above still answers.
        pass
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# The digest: records with ids
# ---------------------------------------------------------------------------

# An entity id anywhere in a message, overlapping matches included, so
# "states.sensor.x.attributes" still offers "sensor.x"; only ids the house
# has are kept, which is what keeps a file name or a version out.
_ID_IN_TEXT = re.compile(r"(?=(?<![a-z0-9_])([a-z_]+\.[a-z0-9_]+))")
MIN_DEVICE_NAME = 6


_ADDRESS_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")


def _host_of(url) -> str:
    """The host of a device's configuration URL, or "" — how a log line
    that names only an address is traced to the device at it."""
    from urllib.parse import urlparse  # noqa: PLC0415
    try:
        return str(urlparse(str(url or "")).hostname or "")
    except ValueError:
        return ""


def _named_in(message: str, known: set[str], devices: list,
              integration: str = "",
              device_domains: dict | None = None,
              own_names: dict | None = None) -> tuple[list, list]:
    """``(entity ids, device ids)`` a log message names: ids the house has,
    and registry devices whose own name (or address) appears in it.

    **A device is named only by its own integration's line** (#434). A
    word match is a guess, and a guess across integrations is how "LIFX is
    logging the same error" was filed on an unrelated motion sensor whose
    name happened to be in the message: the device has to carry an entity
    of the integration the line came from. A line whose integration cannot
    be told names no device by its name at all — there is nothing to check
    the guess against. An entity id written out in the message is not a
    guess and is kept whoever logged it."""
    text = str(message or "")
    ents = sorted({m.group(1) for m in _ID_IN_TEXT.finditer(text)
                   if m.group(1) in known})
    # An entity of the logging integration's own, by the name the house
    # gave it ("Kitchen blind did not respond"): the line names the blind,
    # not the motor's device name. ``own_names`` holds only that
    # integration's entities, so this is never a guess across integrations.
    for eid, name in sorted((own_names or {}).items()):
        if (eid not in ents and len(name) >= MIN_DEVICE_NAME
                and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)",
                              text, re.I)):
            ents.append(eid)
    ents = sorted(ents)
    devs = []
    addresses = set(_ADDRESS_RE.findall(text))
    for d in devices or []:
        if not isinstance(d, dict) or not d.get("id"):
            continue
        if device_domains is not None and (
                not integration
                or integration not in (device_domains.get(str(d["id"]))
                                       or ())):
            continue
        host = _host_of(d.get("configuration_url"))
        if host and host in addresses:
            devs.append(str(d["id"]))
            continue
        for name in {str(d.get("name_by_user") or ""), str(d.get("name") or "")}:
            if len(name) >= MIN_DEVICE_NAME and re.search(
                    r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I):
                devs.append(str(d["id"]))
                break
    return ents[:4], sorted(set(devs))[:4]


def _is_frontend(logger: str) -> bool:
    """A record the browser wrote: Home Assistant files a frontend error
    under ``frontend.js.<build>.<version>``."""
    name = str(logger or "")
    return name == "frontend" or name.startswith("frontend.")


def _refers(user_text: str, eid: str) -> bool:
    return bool(re.search(r"(?<![\w])" + re.escape(eid) + r"(?![\w])",
                          user_text))


def _device_domains(platforms: dict | None,
                    entity_devices: dict | None) -> dict | None:
    """``{device id: {integrations}}`` off the registry's entities, or None
    when the registry was not handed in (nothing to check a name against,
    so a caller with no registry keeps the old reading)."""
    if not platforms or entity_devices is None:
        return None
    out: dict[str, set] = {}
    for eid, dev in entity_devices.items():
        if dev and platforms.get(eid):
            out.setdefault(str(dev), set()).add(str(platforms[eid]))
    return out


def _log_records(rows: list, now: float, known: set[str] | None = None,
                 devices: list | None = None, user_text: str | None = None,
                 platforms: dict | None = None,
                 manifests: list | None = None,
                 entity_devices: dict | None = None,
                 friendly: dict | None = None) -> list[dict]:
    out = []
    for row in rows:
        if not isinstance(row, dict) or row.get("level") not in LOG_LEVELS:
            continue
        count = int(row.get("count") or 1)
        if row.get("level") == "WARNING" and count < 2:
            continue
        message = row.get("message")
        first = message[0] if isinstance(message, list) and message else message
        source = row.get("source")
        where = (f"{source[0]}:{source[1]}" if isinstance(source, list)
                 and len(source) >= 2 else str(source or ""))
        logger = str(row.get("name") or "")
        rec = {
            "id": _rid("log", logger, where, str(first or "")[:80]),
            "kind": "log", "level": row.get("level"), "logger": logger[:80],
            "integration": integration_of(logger, manifests),
            "where": where[:120], "message": _redact(first or ""),
            "count": count,
            "last_hours_ago": round(max(0.0, now - float(
                row.get("timestamp") or now)) / 3600, 1),
        }
        # When it began, where Core says: how long a problem has gone on is
        # half of whether it is one (`hold_transient`).
        began, ended = row.get("first_occurred"), row.get("timestamp")
        if all(isinstance(t, (int, float)) and not isinstance(t, bool)
               for t in (began, ended)):
            rec["lasted_hours"] = round(max(0.0, float(ended) - float(began))
                                        / 3600, 1)
        # A browser's error line carries the browser's user agent, and a
        # phone's model in it is not the device the error is about: the
        # frontend's records name no device by name.
        own_names = ({e: str(n) for e, n in (friendly or {}).items()
                      if n and (platforms or {}).get(e) == rec["integration"]}
                     if rec["integration"] and not _is_frontend(logger)
                     else None)
        ents, devs = _named_in(str(first or ""), known or set(),
                               None if _is_frontend(logger) else devices,
                               rec["integration"],
                               _device_domains(platforms, entity_devices),
                               own_names)
        if ents:
            rec["entities"] = ents
            owners = sorted({(platforms or {}).get(e) for e in ents} - {None, ""})
            if len(owners) == 1:
                # The integration that provides what the line is about —
                # which is not always the logger that printed it.
                rec["owner"] = owners[0]
            if user_text is not None:
                # Whether anything the owner wrote refers to it: a template
                # entity is theirs by construction, and otherwise the id
                # has to appear in their config. Absent means "could not
                # tell", never "no".
                rec["referenced_by_you"] = any(
                    (platforms or {}).get(e) == "template"
                    or _refers(user_text, e) for e in ents)
        if devs:
            rec["devices"] = devs
        out.append(rec)
    order = {"CRITICAL": 0, "ERROR": 1, "WARNING": 2}
    out.sort(key=lambda r: (order.get(r["level"], 3), -r["count"], r["id"]))
    return out[:MAX_LOG_RECORDS]


_LOGGER_RE = re.compile(
    r"^(?:homeassistant\.components|custom_components)\.([a-z0-9_]+)")


def integration_of(logger: str, manifests: list | None = None) -> str:
    """The integration a log line came from, off its logger name, or "".

    Core's and a custom integration's own loggers carry the domain; a
    library's (`pywemo.ouimeaux_device`) is matched against the loggers
    each integration's manifest declares."""
    name = str(logger or "")
    for m in manifests or []:
        if not isinstance(m, dict) or not m.get("domain"):
            continue
        for prefix in m.get("loggers") or []:
            prefix = str(prefix or "")
            if prefix and (name == prefix or name.startswith(prefix + ".")):
                return str(m["domain"])
    match = _LOGGER_RE.match(name)
    return match.group(1) if match else ""


def _hours_since(value, now: float) -> float | None:
    from checks._util import parse_ts
    ts = parse_ts(value)
    return None if ts is None else round(max(0.0, now - ts) / 3600, 1)


def _zha_records(rows: list, now: float, areas: dict) -> list[dict]:
    out = []
    for dev in rows:
        if not isinstance(dev, dict) or not dev.get("ieee"):
            continue
        dtype = str(dev.get("device_type") or "")
        lqi = dev.get("lqi")
        seen = _hours_since(dev.get("last_seen"), now)
        weak = isinstance(lqi, (int, float)) and lqi < WEAK_LQI
        unseen = seen is not None and seen > UNSEEN_HOURS
        down = dev.get("available") is False
        # Every router (the mesh is made of them) and every device that is
        # struggling; a healthy end device is noise in a root-cause table.
        if dtype not in ("Router", "Coordinator") and not (weak or unseen or down):
            continue
        rec = {"id": f"zha:{dev['ieee']}", "kind": "zigbee",
               "name": str(dev.get("user_given_name") or dev.get("name")
                           or dev["ieee"])[:80],
               "type": dtype or "unknown",
               "power": str(dev.get("power_source") or "")[:30],
               "available": dev.get("available") is not False,
               "lqi": lqi, "rssi": dev.get("rssi"), "last_seen_hours": seen,
               "area": areas.get(str(dev.get("area_id") or ""), "")}
        neighbours = dev.get("neighbors")
        if isinstance(neighbours, list) and neighbours:
            rec["neighbours"] = [
                {"ieee": str(n.get("ieee") or "")[:30],
                 "relationship": str(n.get("relationship") or "")[:20],
                 "lqi": n.get("lqi")}
                for n in neighbours[:6] if isinstance(n, dict)]
        if dev.get("device_reg_id"):
            rec["device_id"] = str(dev["device_reg_id"])
        out.append(rec)
    out.sort(key=lambda r: (r["type"] != "Coordinator", r["type"] != "Router",
                            r["id"]))
    return out[:MAX_ZHA_RECORDS]


def _zwave_records(states: dict, entities: list, devices: list) -> list[dict]:
    # One answer to "is this the node status sensor" — the registered
    # translation key or unique id, never the entity id's suffix alone.
    from checks.devices import is_node_status
    names = {str(d.get("id")): str(d.get("name_by_user") or d.get("name") or "")
             for d in devices if isinstance(d, dict)}
    by_device: dict[str, dict] = {}
    # What each node carries, as the Zigbee records name theirs: so a
    # cause about the node can name the pump a person knows it as, and the
    # entity a run names is one the records hold (`parse_causes`).
    owned: dict[str, list] = {}
    for reg in entities:
        if not isinstance(reg, dict) or reg.get("platform") != "zwave_js":
            continue
        dev_id = str(reg.get("device_id") or "")
        eid = str(reg.get("entity_id") or "")
        if not dev_id or not eid:
            continue
        owned.setdefault(dev_id, []).append(
            (1 if reg.get("entity_category") else 0, eid))
        uid = str(reg.get("unique_id") or "")
        state = (states.get(eid) or {}).get("state")
        match = _STAT_RE.search(uid)
        if match:
            by_device.setdefault(dev_id, {})[match.group(1)] = state
        elif is_node_status(eid, reg):
            by_device.setdefault(dev_id, {})["status"] = state
    out = []
    for dev_id, stats in sorted(by_device.items()):
        status = stats.get("status")
        dropped = sum(_num(stats.get(k)) for k in
                      ("commandsDroppedTX", "commandsDroppedRX"))
        timeouts = _num(stats.get("timeoutResponse"))
        if status not in ("dead",) and dropped <= 0 and timeouts <= 0:
            continue
        out.append({"id": f"zw:{dev_id}", "kind": "zwave",
                    "name": names.get(dev_id, dev_id)[:80],
                    "status": status, "stats": {k: v for k, v in stats.items()
                                                if k != "status"},
                    "entities": [e for _c, e in sorted(owned.get(dev_id)
                                                       or [])][:4]})
    return out[:MAX_ZWAVE_RECORDS]


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _router_switch_records(automations: list, zha: list[dict],
                           entities: list) -> list[dict]:
    """Automations that switch off something that is a Zigbee router."""
    from checks._util import walk
    routers = {r["device_id"]: r["id"] for r in zha
               if r.get("type") == "Router" and r.get("device_id")}
    if not routers:
        return []
    owned = {str(e.get("entity_id")): routers[str(e.get("device_id"))]
             for e in entities if isinstance(e, dict)
             and str(e.get("device_id") or "") in routers}
    out = []
    for auto in automations or []:
        if not isinstance(auto, dict):
            continue
        hits: set[str] = set()
        for node in walk(auto):
            if not isinstance(node, dict):
                continue
            service = node.get("action") or node.get("service")
            if not isinstance(service, str) or not service.endswith(
                    (".turn_off", ".toggle")):
                continue
            for holder in (node, node.get("target"), node.get("data")):
                if not isinstance(holder, dict):
                    continue
                ids = holder.get("entity_id")
                for eid in ids if isinstance(ids, list) else [ids]:
                    if isinstance(eid, str) and eid in owned:
                        hits.add(eid)
        if hits:
            aid = str(auto.get("id") or auto.get("alias") or "")
            out.append({"id": _rid("auto", aid), "kind": "automation",
                        "automation": str(auto.get("alias") or aid)[:80],
                        "automation_id": aid[:64],
                        "switches_off": sorted(hits),
                        "routers": sorted({owned[e] for e in hits})})
        if len(out) >= MAX_AUTO_RECORDS:
            break
    return out


def _representatives(entities: list) -> tuple[dict, dict]:
    """`({device id: entity}, {integration: entity})` — one deterministic
    entity a cause about a device or an integration is filed under.

    The first sorted entity id, preferring one with no entity category: a
    node's status or statistics sensor is a reading ABOUT the device, and a
    cause filed under it would fold and be corrected against a diagnostic
    nobody looks at. Only ids the registry holds; never an invented one.
    """
    by_device: dict[str, list] = {}
    by_platform: dict[str, list] = {}
    for e in entities or []:
        if not isinstance(e, dict) or not e.get("entity_id"):
            continue
        # A device_tracker is where the device is, never what went wrong
        # with it, so it is the last choice of subject.
        rank = (1 if e.get("entity_category") else 0,
                1 if str(e["entity_id"]).startswith("device_tracker.") else 0,
                str(e["entity_id"]))
        if e.get("device_id"):
            by_device.setdefault(str(e["device_id"]), []).append(rank)
        if e.get("platform"):
            by_platform.setdefault(str(e["platform"]), []).append(rank)
    return ({k: min(v)[-1] for k, v in by_device.items()},
            {k: min(v)[-1] for k, v in by_platform.items()})


# Which records name a device or a rule (the cause is ABOUT it) and which
# name an integration (a log line: the cause happened IN it). A cause
# citing both is filed under the device.
_DEVICE_KINDS = ("zigbee", "zwave", "automation")


# The integrations whose entities are each a rule somebody wrote, not a
# device: one of them standing for "the integration" is an arbitrary
# automation, and a cause about automations filed under it was a finding
# about a rule its config never touched (#434).
RULE_DOMAINS = frozenset({"automation", "script", "scene", "template"})


def log_subjects(rec: dict, platforms: dict, known: set[str]) -> list[str]:
    """The entities a log record may be filed under, best first (#434).

    Resolved from the line itself and never from a word match against
    some other integration's thing: the automation, script or scene its
    own logger names; an entity id the message writes out that belongs to
    the integration the line came from (or any such id when the logger
    names no integration, or a rule's id); and nothing else here — a
    device the message names is already its own integration's
    (`_named_in`) and is resolved through it by the caller.
    """
    out: list[str] = []
    m = _CALLER_LOGGER.match(str(rec.get("logger") or ""))
    if m:
        caller = f"{m.group(1)}.{m.group(2)}"
        if caller in known:
            out.append(caller)
    integration = str(rec.get("integration") or "")
    for eid in rec.get("entities") or []:
        domain = eid.split(".", 1)[0]
        if (not integration or platforms.get(eid) == integration
                or domain in RULE_DOMAINS):
            if eid not in out:
                out.append(eid)
    return out


def _subjects(records: list[dict], entities: list,
              wide: dict | None = None,
              known: set[str] | None = None,
              device_rows: list | None = None) -> dict[str, str]:
    """`{record id: entity}` for every record a subject is known for.

    ``wide``, when handed, is filled with ``{record id: integration}`` for
    the log records that name nothing of their integration's: such a row
    is about the integration as a whole and is filed on no entity, which
    is what lets every check that saw the same outage be one card
    (`findings_store`'s integration fold). ``device_rows`` (the device
    registry) says which hub each device hangs off, for a line naming
    several of one hub's things."""
    devices, platforms = _representatives(entities)
    entity_platform = {str(e["entity_id"]): str(e.get("platform") or "")
                       for e in entities or []
                       if isinstance(e, dict) and e.get("entity_id")}
    by_device: dict[str, list[str]] = {}
    for e in entities or []:
        if isinstance(e, dict) and e.get("entity_id") and e.get("device_id"):
            by_device.setdefault(str(e["device_id"]), []).append(
                str(e["entity_id"]))
    entity_device = {str(e["entity_id"]): str(e.get("device_id") or "")
                     for e in entities or []
                     if isinstance(e, dict) and e.get("entity_id")
                     and e.get("device_id")}
    via = {str(d["id"]): str(d.get("via_device_id") or "")
           for d in device_rows or [] if isinstance(d, dict) and d.get("id")}

    def hub_of(ents: list[str], devs: list[str], integration: str) -> str:
        """The one hub every named thing hangs off, as that hub's own
        entity of the logging integration — or "" when they do not share
        one: several things named is a cause about all of them, and
        filing it on one of them would be a guess."""
        boxes = {entity_device.get(e, "") for e in ents} | set(devs)
        hubs = {via.get(b, "") for b in boxes}
        if len(boxes) < 2 or len(hubs) != 1 or "" in hubs:
            return ""
        hub = hubs.pop()
        own = sorted(e for e in by_device.get(hub, [])
                     if not integration
                     or entity_platform.get(e) == integration)
        rep = devices.get(hub, "")
        return rep if rep in own else (own[0] if own else "")

    out: dict[str, str] = {}
    for rec in records:
        eid = ""
        if rec["kind"] == "zigbee":
            eid = devices.get(str(rec.get("device_id") or ""), "")
        elif rec["kind"] == "zwave":
            eid = devices.get(rec["id"].split(":", 1)[1], "")
        elif rec["kind"] == "automation":
            eid = (sorted(rec.get("switches_off") or []) or [""])[0]
        elif rec["kind"] == "log":
            integration = str(rec.get("integration") or "")
            named = log_subjects(rec, entity_platform,
                                 set(entity_platform) | set(known or ()))
            devs = rec.get("devices") or []
            if len(named) == 1 or (named and named[0].split(".", 1)[0]
                                   in RULE_DOMAINS
                                   and _CALLER_LOGGER.match(
                                       str(rec.get("logger") or ""))):
                eid = named[0]
            elif not named and len(devs) == 1:
                # The device's own entity of the integration that logged,
                # never another integration's entity on the same box.
                own = sorted(e for e in by_device.get(devs[0], [])
                             if not integration
                             or entity_platform.get(e) == integration)
                rep = devices.get(devs[0], "")
                eid = rep if rep in own else (own[0] if own else "")
            elif len(named) > 1 or len(devs) > 1:
                eid = hub_of(named, devs, integration)
            if not eid and not (rec.get("entities") or devs):
                # A line that names nothing of the integration's is about
                # the integration as a whole: it carries the integration
                # (the fold's key) and NO entity. It used to be filed on the
                # integration's first entity — another cover of the same
                # hub than the blind the error was about.
                domain = integration or str(rec.get("owner") or "")
                if (domain and domain not in RULE_DOMAINS
                        and platforms.get(domain) and wide is not None):
                    wide[rec["id"]] = domain
        if eid:
            out[rec["id"]] = eid
    return out


def subject_of(records: list[str], dig: dict) -> str:
    """The entity a cause citing ``records`` is filed under, or "".

    Read off the digest's own records, device-level ones before log lines,
    in the order the cause cites them — so the same cause is the same
    entity every night, and a cause about nothing the registry holds stays
    about nothing.
    """
    subjects = dig.get("subjects") or {}
    kinds = {r["id"]: r["kind"] for r in dig.get("records") or []}
    for wanted in (True, False):
        for rid in records:
            if (kinds.get(rid) in _DEVICE_KINDS) == wanted and subjects.get(rid):
                return subjects[rid]
    return ""


def _friendly_names(states: dict) -> dict[str, str]:
    out = {}
    for eid, st in (states or {}).items():
        attrs = (st or {}).get("attributes") if isinstance(st, dict) else None
        friendly = str((attrs or {}).get("friendly_name") or "").strip()
        if friendly:
            out[str(eid)] = friendly
    return out


def answered_down(snoozed, ignored, states, now: float) -> set[str]:
    """The entities a card of this check was answered about and that are
    still down: ``snoozed`` rows asleep, ``ignored`` ledger entries answered
    Wrong ("expected, they are unplugged"). The answer holds while the plug
    stays out; the day it reports again it is a different situation and the
    answer is spent. ``states`` is the house as the pass read it; without
    it nothing is held, because "still down" is not something to guess."""
    if not isinstance(states, dict) or not states:
        return set()
    out: set[str] = set()
    rows = [r for r in snoozed or () if float(r.get("snoozed_until") or 0) > now]
    for row in [*rows, *(ignored or ())]:
        if row.get("source") != SOURCE:
            continue
        for eid in [row.get("entity_id"), *(row.get("items") or ()),
                    *(row.get("about") or ())]:
            eid = str(eid or "")
            st = states.get(eid)
            # Still down, or gone from the house altogether (#789): a plug
            # removed is as out as a plug pulled, and is not coming back.
            if (isinstance(st, dict) and str(st.get("state") or "") in _DOWN) \
                    or (st is None and "." in eid and " " not in eid):
                out.add(eid)
    return out


# What a log message's identity is NOT: counts, times, ids and hex. Entity
# ids and the step ("at pos 2") are kept, because they are which error it is.
_ID_NOISE = re.compile(r"\b[0-9a-f]{6,}\b|\b[0-9a-f]{8}-[0-9a-f-]{20,}\b")
_ERROR_WORDS = re.compile(r"[a-z_]+\.[a-z0-9_]+|\bpos \d+|[a-z0-9]+")
_ALIAS_LEAD = re.compile(r"^[^:]{1,120}:\s+")


def _error_identity(message: str) -> str:
    """The words that make an error the error it is, folded: the same
    failure logged tomorrow with another count, time or context id is the
    same identity, and a different step or a different target is not."""
    text = _ALIAS_LEAD.sub("", str(message or "").lower(), count=1)
    text = _ID_NOISE.sub(" ", text)
    # A word with a digit in it is a count, a time or an id — except the
    # step and an entity id, which are which error this is.
    words = [w for w in _ERROR_WORDS.findall(text)
             if "." in w or w.startswith("pos ") or w.isalpha()]
    return " ".join(words)[:240]


def explain_key(rec: dict) -> str:
    """The identity an owner's explanation of an automation's error is
    remembered under: the automation and the error's own words, or "" for
    a record that is not about an automation.

    An entity and the producer are not enough (#578): "this automation
    switches the light off and leaves the lamp powered on purpose" answers
    that error on that automation, and a different error on the same
    automation is news."""
    if not isinstance(rec, dict):
        return ""
    if rec.get("kind") == "automation":
        aid = str(rec.get("automation_id") or rec.get("automation") or "")
        offs = ",".join(sorted(str(e) for e in rec.get("switches_off") or ()))
        return f"automation:{aid}|switches off {offs}" if aid else ""
    if rec.get("kind") != "log":
        return ""
    m = _CALLER_LOGGER.match(str(rec.get("logger") or ""))
    if not m or m.group(1) not in ("automation", "script"):
        return ""
    said = _error_identity(rec.get("message") or "")
    return f"{m.group(1)}:{m.group(2)}|{said}" if said else ""


def reach_key(rec: dict, states: dict, entity_device: dict) -> str:
    """A second identity for an automation's error about a device that is
    not answering now (#1260): the automation and the devices it could not
    reach, whatever the error's words say. A lamp switched off at the lamp
    drops off the network, and the integration words "did not respond" a
    different way from night to night, so the word identity alone came back
    as news after the owner had said it is intended. Only while one of the
    error's own entities is down at the review: the same automation failing
    at a device that answers is a different error and is filed. "" for a
    record that is not an automation's, names no entity, or whose entities
    all answer."""
    if not isinstance(rec, dict) or rec.get("kind") != "log":
        return ""
    m = _CALLER_LOGGER.match(str(rec.get("logger") or ""))
    if not m or m.group(1) not in ("automation", "script"):
        return ""
    down = set()
    for eid in rec.get("entities") or ():
        st = (states or {}).get(str(eid))
        if isinstance(st, dict) and str(st.get("state") or "") in _DOWN:
            down.add(str((entity_device or {}).get(str(eid)) or eid))
    if not down:
        return ""
    return f"{m.group(1)}:{m.group(2)}|did not reach {','.join(sorted(down))}"


def explain_keys(rec: dict, reach: str = "") -> set[str]:
    """Every identity an explanation of ``rec`` is remembered under: its
    words (`explain_key`) and, for a device not answering, ``reach``."""
    return {k for k in (explain_key(rec), reach) if k}


MAX_EXPLAINED = 300


def explained(state: dict, settled, now: float) -> set[str]:
    """The automation errors the owner has explained, by `explain_key`.

    An overnight card about an automation answered Wrong WITH a reason
    ("it is meant to switch the light and leave the lamp powered") is an
    explanation of the records that card stood on, which the pass kept on
    the card's anchor. They are remembered in this check's own state, so
    the answer holds for as long as the error is the same error — however
    the card would be worded and whatever entity it would be filed on.
    Updates ``state["explained"]``; returns every remembered key."""
    import findings_store  # noqa: PLC0415
    memo = state.setdefault("explained", {})
    if not isinstance(memo, dict):
        memo = state["explained"] = {}
    by_text: dict[str, set[str]] = {}
    for anchor in (state.get("anchors") or {}).values():
        if isinstance(anchor, dict) and anchor.get("explains"):
            by_text.setdefault(findings_store.normalize(
                anchor.get("text") or ""), set()).update(
                    str(k) for k in anchor["explains"])
    for entry in settled or ():
        if (not isinstance(entry, dict) or entry.get("source") != SOURCE
                or entry.get("kind") != "ignored"
                or not str(entry.get("note") or "").strip()):
            continue
        key = str(entry.get("key") or "") or findings_store.normalize(
            entry.get("text") or "")
        for k in by_text.get(key, ()):
            memo.setdefault(k, {"at": int(now),
                                "note": str(entry["note"]).strip()[:200]})
    if len(memo) > MAX_EXPLAINED:
        keep = sorted(memo, key=lambda k: memo[k].get("at", 0))[-MAX_EXPLAINED:]
        state["explained"] = memo = {k: memo[k] for k in keep}
    return set(memo)


def _outage_names(collected: dict, reg: list[dict], outages) -> set[str]:
    """Everything a log line may call one of these devices."""
    friendly = _friendly_names(collected.get("states") or {})
    out = {n for e in reg if str(e.get("device_id") or "") in outages
           for n in (str(e["entity_id"]), friendly.get(str(e["entity_id"])))}
    for d in collected.get("devices") or []:
        if isinstance(d, dict) and str(d.get("id") or "") in outages:
            out |= {d.get("name_by_user"), d.get("name"),
                    _host_of(d.get("configuration_url"))}
    return {str(n) for n in out if n}


def digest(collected: dict, now: float, set_aside=frozenset(),
           explained_keys=frozenset(), outages=frozenset()) -> dict:
    """The records a pass reasons over, with ids.

    ``set_aside`` is the entities the owner set aside on the offline and
    link checks (answered Wrong, snoozed, said to be out of use): a log
    line about one of them — by an entity it names, or the device it is
    on — and the device's own Zigbee or Z-Wave record are held back the way
    that check holds its row, so the overnight pass does not file the same
    device under a new name. ``explained_keys`` is the automation errors the owner
    explained (`explained`): those records are not handed to the run.
    ``outages`` is the devices left out of a card for an outage that still
    stands (`left_out.outage_devices`): of theirs only what says the device
    is offline is held back, and anything else is handed over."""
    zha = _zha_records(collected.get("zha") or [], now,
                       collected.get("areas") or {})
    # What each mesh device carries, so a cause about a router can name
    # the light or plug a person knows it as.
    owned: dict[str, list[str]] = {}
    for e in collected.get("entities") or []:
        if isinstance(e, dict) and e.get("device_id") and e.get("entity_id"):
            owned.setdefault(str(e["device_id"]), []).append(str(e["entity_id"]))
    for rec in zha:
        if rec.get("device_id") in owned:
            rec["entities"] = sorted(owned[rec["device_id"]])[:4]
    reg = [e for e in collected.get("entities") or [] if isinstance(e, dict)
           and e.get("entity_id")]
    known = ({str(e["entity_id"]) for e in reg}
             | set((collected.get("states") or {}).keys()))
    platforms = {str(e["entity_id"]): str(e.get("platform") or "") for e in reg}
    manifests = collected.get("manifests") or []
    logs = _log_records(collected.get("log") or [], now, known,
                        collected.get("devices") or [],
                        collected.get("user_text"), platforms, manifests,
                        {str(e["entity_id"]): str(e.get("device_id") or "")
                         for e in reg if e.get("device_id")},
                        _friendly_names(collected.get("states") or {}))
    manifest_names = {str(m.get("domain")): str(m.get("name") or "")
                      for m in manifests if isinstance(m, dict)
                      and m.get("domain") and m.get("name")}
    aside = {str(e) for e in set_aside or ()}
    aside_devices = {str(e.get("device_id")) for e in reg
                     if str(e["entity_id"]) in aside and e.get("device_id")}
    reg_device = {str(e["entity_id"]): str(e.get("device_id") or "")
                  for e in reg if e.get("device_id")}
    outage_names = _outage_names(collected, reg, outages)
    kept = []
    callers = _brain_callers(collected)
    refusals = [t for t in collected.get("limit_refusals") or ()
                if isinstance(t, (int, float))]
    limited: list[dict] = []
    for rec in logs:
        # A brAIn automation failing while the usage limit refused brAIn's
        # runs is the limit, already a fault that names it (#1669); a
        # failure after the window resets is handed over as any other.
        if _limit_explains(rec, callers, refusals, now):
            # Said once, on the usage limit's own status, never as a cause
            # of its own (#2237).
            limited.append(rec)
            continue
        # A line about calls to an entity the house no longer has at all —
        # in neither the states nor the registry — names it as GONE: the
        # automations, scripts and scenes still aimed at it are what is
        # left, and "bring it back online" is no step (#789).
        gone = gone_targets(rec.get("message"), known)
        if gone:
            rec["gone"] = gone
            rec["entities"] = sorted(set(rec.get("entities") or ())
                                     | set(gone))[:4]
        ents = set(rec.get("entities") or [])
        devs = set(rec.get("devices") or [])
        if (ents or devs) and ents <= aside and devs <= aside_devices:
            continue
        said = rec.get("message") or ""
        on = devs | {reg_device.get(e, "") for e in ents}
        if on and on <= outages and left_out.only_gone(
                # The automation that made the call is not what failed.
                _ALIAS_LEAD.sub("", said, count=1) if _MISSING_RE.search(said)
                else said, outage_names):
            continue
        if rec.get("integration") in manifest_names:
            rec["integration_name"] = manifest_names[rec["integration"]]
        if _MISSING_RE.search(rec.get("message") or ""):
            made_by = called_by(rec, collected)
            if made_by:
                rec["called_by"] = made_by
        kept.append(rec)
    logs = kept
    # And the mesh's own records the same way (#1263, #1264): a device set
    # aside on a link or offline check, held by "don't remind me", or said
    # to be out of use is not handed to the run as Zigbee or Z-Wave trouble
    # either, which is the same device under the mesh's name.
    zha = [r for r in zha if str(r.get("device_id") or "") not in aside_devices]
    zwave = [r for r in _zwave_records(collected.get("states") or {},
                                       collected.get("entities") or [],
                                       collected.get("devices") or [])
             if str(r.get("id") or "").removeprefix("zw:") not in aside_devices
             and not (r["status"] == "dead" and r["id"][3:] in outages)]
    heard = [r for r in zha if r.get("device_id") not in outages
             or (r["available"] and (r["last_seen_hours"] or 0) <= UNSEEN_HOURS)]
    records = (logs + heard + zwave
               + _router_switch_records(collected.get("automations") or [],
                                        zha, collected.get("entities") or []))
    # An automation error the owner explained is that error, answered: it
    # is not handed to the run again, and a different error is (#578).
    gone = {str(k) for k in explained_keys or ()}
    states_read = collected.get("states") or {}
    reach = {str(r.get("id") or ""): k for r in records
             if (k := reach_key(r, states_read, reg_device))}
    explained_n = 0
    if gone:
        kept = [r for r in records
                if not explain_keys(r, reach.get(str(r.get("id") or "")))
                & gone]
        explained_n = len(records) - len(kept)
        records = kept
    # `subjects` rides beside the records and never in the prompt (`frame`
    # sends the records alone): it is the code's answer to which entity a
    # cause is about, not something for the run to choose from.
    # Which device each entity is on, for the entities a cause can name —
    # so "which problem is this cause about" can be asked of a device.
    named: set[str] = set()
    for r in records:
        named |= _record_entities(r)
    entity_device = {str(e["entity_id"]): str(e.get("device_id") or "")
                     for e in reg if e.get("device_id")
                     and str(e["entity_id"]) in named}
    # What every entity and device is called, for `_unrelated`: a cause's
    # prose may name only what its own records are about. Beside the
    # records and never in the prompt, `subjects`' reason.
    names = {}
    for eid, st in (collected.get("states") or {}).items():
        attrs = (st or {}).get("attributes") if isinstance(st, dict) else None
        friendly = str((attrs or {}).get("friendly_name") or "").strip()
        names[str(eid)] = friendly
    for eid in known:
        names.setdefault(eid, "")
    # An entity gone from the house has no friendly name left: the words of
    # its id are what a person last called it, never the id itself.
    for r in logs:
        for eid in r.get("gone") or ():
            names.setdefault(eid, gone_name(eid))
    device_names = {}
    for d in collected.get("devices") or []:
        if isinstance(d, dict) and d.get("id"):
            device_names[str(d["id"])] = [
                n for n in {str(d.get("name_by_user") or ""),
                            str(d.get("name") or "")} if n]
    entity_devices = {str(e["entity_id"]): str(e.get("device_id") or "")
                      for e in reg if e.get("device_id")}
    wide: dict[str, str] = {}
    # What every entity of an integration a record is from reads now, and
    # of every entity a record names: the facts its detail says
    # (`_evidence_said`). Beside the records and never in the prompt.
    domains = {str(r.get(k) or "") for r in records
               for k in ("integration", "owner")} - {""}
    raw_states = collected.get("states") or {}
    states_now = {}
    for eid in sorted(set(platforms) | named):
        if eid in named or platforms.get(eid) in domains:
            st = raw_states.get(eid)
            if isinstance(st, dict):
                states_now[eid] = str(st.get("state") or "")
        if len(states_now) >= 400:
            break
    # The house as it is at the review, for `hold_transient`: the state of
    # every entity of an integration a log line came from (and of every
    # entity a line names), and how each integration's config entries are
    # doing. Beside the records and never in the prompt, `subjects`' reason.
    log_domains = {str(r.get(k) or "") for r in logs
                   for k in ("integration", "owner")} - {""}
    log_named: set[str] = set()
    for r in logs:
        log_named |= set(r.get("entities") or [])
    health = {}
    for eid, st in (collected.get("states") or {}).items():
        if (platforms.get(str(eid)) in log_domains or eid in log_named) \
                and isinstance(st, dict):
            health[str(eid)] = {"state": str(st.get("state") or ""),
                                "since_h": _hours_since(st.get("last_changed"), now)}
    # Which unavailable media players are only switched off, read off
    # their own history (`sleeps_when_off`), for `hold_transient`. Beside
    # the records and never in the prompt.
    asleep = {}
    for eid, series in (collected.get("history") or {}).items():
        if str(eid).startswith("media_player.") and sleeps_when_off(series, now):
            asleep[str(eid)] = True
    entry_states: dict[str, list[str]] = {}
    for e in collected.get("config_entries") or []:
        if isinstance(e, dict) and e.get("domain") in log_domains:
            entry_states.setdefault(str(e["domain"]), []).append(
                str(e.get("state") or ""))
    friendly = _friendly_names(collected.get("states") or {})
    return {"records": records,
            "explained": explained_n,
            # The brAIn automations whose failures were the usage limit's
            # refusals: named on the limit's one status, beside the records
            # and never in the prompt.
            "limit_held": _limit_names(limited, friendly),
            # Beside the records, never in the prompt (`reach_key`).
            "reach": reach,
            "states_now": states_now,
            "health": health, "entry_states": entry_states,
            "asleep": asleep,
            "integration_names": integration_names(
                records, collected.get("config_entries") or [],
                collected.get("manifests") or []),
            "subjects": _subjects(records, collected.get("entities") or [],
                                  wide, known, collected.get("devices")),
            "wide": wide,
            "platforms": platforms,
            "entity_device": entity_device,
            "names": names, "device_names": device_names,
            "entity_devices": entity_devices,
            "area_names": sorted({str(v).lower() for v in
                                  (collected.get("areas") or {}).values() if v}),
            "available": dict(collected.get("available") or {})}


def integration_names(records: list[dict], entries: list[dict],
                      manifests: list[dict]) -> dict[str, str]:
    """`{domain: name}` for every integration a record names, as Home
    Assistant shows it: the manifest's name, else the title of its only
    config entry, else the domain spelled as words. Never the domain."""
    by_manifest = {str(m.get("domain") or ""): str(m.get("name") or "").strip()
                   for m in manifests if m.get("domain")}
    titles: dict[str, list[str]] = {}
    for e in entries:
        if e.get("domain") and str(e.get("title") or "").strip():
            titles.setdefault(str(e["domain"]), []).append(
                str(e["title"]).strip())
    out: dict[str, str] = {}
    for rec in records:
        for key in ("integration", "owner"):
            domain = str(rec.get(key) or "")
            if not domain or domain in out:
                continue
            only = titles.get(domain) or []
            out[domain] = (by_manifest.get(domain)
                           or (only[0] if len(only) == 1 else "")
                           or spell_integration(domain))
    return out


def integration_name(domain: str, dig: dict) -> str:
    return ((dig.get("integration_names") or {}).get(domain)
            or spell_integration(domain))


def plain_slugs(text: str, dig: dict) -> str:
    """``text`` with every integration domain the digest knows that a
    person would read as a key (`bambu_lab`) said as the integration's
    name."""
    for domain, name in (dig.get("integration_names") or {}).items():
        if "_" in domain and name:
            text = re.sub(r"(?<![\w.])" + re.escape(domain) + r"(?![\w])",
                          name, text)
    return text


def worth_a_run(dig: dict) -> bool:
    """Is there anything here a cause could be made of — decided before
    anything is spawned, so a healthy night costs nothing."""
    for r in dig.get("records") or []:
        if r["kind"] == "log" and (r["level"] in ("CRITICAL", "ERROR")
                                   or r["count"] >= WARNING_COUNT):
            return True
        if r["kind"] == "zigbee" and (not r["available"] or (
                isinstance(r.get("lqi"), (int, float)) and r["lqi"] < WEAK_LQI)
                or (r.get("last_seen_hours") or 0) > UNSEEN_HOURS):
            return True
        if r["kind"] == "zwave":
            return True
    return False


# Person-facing: each cause is filed as a finding the homeowner reads, in
# its title, detail and fix. Log messages are integration text, hence the
# fence. A tool-less schema run; SCHEMA's descriptions carry the limits,
# and `parse_causes` throws away a cause that cites no record it was given.
SYSTEM = prompt_kit.assemble(
    "You are a site-reliability engineer for one Home Assistant house. You "
    "group what went wrong overnight into ROOT CAUSES: the smallest number "
    "of underlying problems that explain the records.",
    inputs=(
        "You are given RECORDS, each with an id: system-log entries, Zigbee "
        "mesh devices (routers, and devices that are offline, unheard or "
        "on a weak link, with link quality and neighbours), Z-Wave nodes with dropped commands or dead "
        "status, and automations that switch off a device that is a Zigbee "
        "router."),
    tools="",
    good=(
        "One cause that explains five records is worth more than five "
        "causes. Each cause says what the records show and the one thing "
        "to do, and cites its records most fundamental first."),
    example=(
        "title \"The bedtime automation switches off the upstairs Zigbee "
        "router\"; detail \"The Landing Lamp plug routes for three "
        "upstairs sensors. The Bedtime automation turns it off at 23:00, "
        "and all three go unavailable within minutes.\"; fix \"Leave the "
        "Landing Lamp plug powered and turn the lamp off at the bulb "
        "instead.\"; severity serious; records the plug's zha record "
        "first, then the three sensors' and the automation's; entity_id "
        "the plug's switch."),
    rules="""\
- One cause is one problem. Records about different devices that do not
  explain each other — a second Z-Wave node's errors, a third device's
  log lines — are separate causes, each with its own fix; never fold
  them into the detail of a cause about something else.
- A log record carrying "referenced_by_you": false names an entity that
  nothing the homeowner wrote (no automation, script or template of
  theirs) refers to: the line comes from the integration, so never tell
  them to edit a template, automation or script for it — name that
  integration as the source.
- A log record carrying "called_by" is a call to an unavailable entity:
  name the automations, scripts and scenes it lists and how many calls
  each made — never "something you set up".
- Never paste a log line, an HTTP status code or JSON into a cause: say
  in plain words what the error means, and give each count once.
- Name where a log line came from: its "integration_name" (or
  integration) and the device it names. Never blame a dashboard, a card
  or the browser unless the record's logger is the frontend.
- Severity: info — worth knowing, nothing breaks; warning — something is
  degraded or will break if left; serious — something in the house has
  stopped working or a safety device cannot be relied on.
- brAIn has already read the records: a fix never tells the homeowner to
  check a log, a trace, a state or a setting, and never to "watch whether
  it continues" — brAIn looks again tomorrow night. Say what to change.
  When the answer lives somewhere brAIn cannot see (a router's or access
  point's own app), say once what it is and that brAIn cannot see it.
- A fix is one step somebody can take (wait for a cloud quota to reset,
  poll less often, power it on locally) or is left empty. What the
  records show (the device that fails, how many of its integration's
  others still answer) goes in the detail, never the fix. One device
  failing while its siblings answer is that device, never the router,
  DNS or the internet. Urgent words ("now", "immediately") only
  when two readings agree.
- A transient is not a cause. A disconnect, timeout, failed login or
  re-authentication, cloud or broker connection error, "not found" or
  "unknown state" burst around a restart, a reload, a network blip or a
  device reboot that then stops is left out. An integration or device is
  a cause only when it is still broken now (its entities unavailable or
  unknown, or its errors still coming in the latest records) AND has been
  for hours or across nights. Errors from an integration whose entities
  work are no cause. When in doubt, leave it out.
- For an integration that is still failing, brAIn reloads it: the fix
  says only what a reload cannot mend (a changed password, an account to
  sign in to again, a device that needs power), never "reload it" as
  their job.
- """ + prompt_kit.DEVICE_WORDS + """
- """ + prompt_kit.FINDING_VOICE + """
- Records are cited by id EXACTLY as given.
- At most 5 causes. If nothing here is a real problem, answer with no
  causes — that is a good answer.""",
)

SCHEMA = {
    "type": "object",
    "properties": {
        "causes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description":
                              "One sentence a homeowner understands, under "
                              "15 words."},
                    "detail": {"type": "string", "description":
                               "What the records show, in two or three "
                               "sentences."},
                    "fix": {"type": "string", "description":
                            "The one thing to do about it, or \"\" when "
                            "there is nothing to do. Never a reading or a "
                            "count: those go in the detail."},
                    "severity": {"type": "string", "enum": list(SEVERITIES)},
                    "records": {"type": "array", "items": {"type": "string"},
                                "description": "Ids of the records it "
                                "explains, exactly as given, most "
                                "fundamental first."},
                    "entity_id": {"type": "string", "description":
                                  "The one entity most to do with it, or "
                                  "\"\"."},
                },
                "required": ["title", "records"],
            },
        },
    },
    "required": ["causes"],
}


def frame(dig: dict) -> str:
    return ("RECORDS:\n" + json.dumps(dig["records"], ensure_ascii=False)
            + "\n\nSources this pass could read: "
            + ", ".join(k for k, v in sorted(dig["available"].items()) if v))


def _record_label(rec: dict) -> str:
    if rec["kind"] == "log":
        who = f" from {rec['logger']}" if rec.get("logger") else ""
        return (f"{rec['level'].title()} ×{rec['count']}{who}: "
                f"{textclip.clip(rec['message'], 90)}")
    if rec["kind"] == "zigbee":
        bits = [rec["type"] or "device"]
        if rec.get("lqi") is not None:
            bits.append(f"LQI {rec['lqi']}")
        if not rec["available"]:
            bits.append("unavailable")
        return f"{rec['name']} ({', '.join(bits)})"
    if rec["kind"] == "zwave":
        return f"{rec['name']} ({rec.get('status') or 'statistics'})"
    return f"{rec['automation']} switches off {', '.join(rec['switches_off'])}"


def _record_entities(rec: dict) -> set[str]:
    return set(rec.get("switches_off") or []) | set(rec.get("entities") or [])


def _groups(by_id: dict, entity_device: dict) -> dict:
    """``{record id: problem}`` — which problem each record is evidence of,
    or absent for a record that names no device (a log line about nothing
    in particular may sit beside anything).

    The Zigbee mesh is one problem however many of its devices a cause
    cites (a router and the sensors behind it are the canonical cause);
    each Z-Wave node is its own; a log line is about the one device it
    names, which is that node's or the mesh's problem when it is one of
    theirs.
    """
    zw = {rid.split(":", 1)[1]: rid for rid, r in by_id.items()
          if r["kind"] == "zwave"}
    mesh = {str(r.get("device_id")) for r in by_id.values()
            if r["kind"] == "zigbee" and r.get("device_id")}

    def of_device(dev: str) -> str:
        if dev in zw:
            return zw[dev]
        if dev in mesh:
            return "mesh"
        return f"dev:{dev}"

    out: dict[str, str] = {}
    for rid, r in by_id.items():
        if r["kind"] in ("zigbee", "automation"):
            out[rid] = "mesh"
        elif r["kind"] == "zwave":
            out[rid] = rid
        elif r["kind"] == "log":
            devs = set(r.get("devices") or [])
            devs |= {entity_device[e] for e in r.get("entities") or []
                     if entity_device.get(e)}
            if len(devs) == 1:
                out[rid] = of_device(devs.pop())
    return out


def _names_of(rec: dict) -> set[str]:
    names = {rec["id"]} | _record_entities(rec)
    for key in ("name", "automation"):
        if rec.get(key) and len(str(rec[key])) >= 4:
            names.add(str(rec[key]))
    return names


_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def _without(text: str, names: set[str]) -> str:
    """``text`` less every sentence that mentions one of ``names``."""
    if not text or not names:
        return text
    lowered = [n.lower() for n in names if n]
    kept = [s for s in _SENTENCES.split(text)
            if not any(n in s.lower() for n in lowered)]
    return " ".join(kept).strip()


_TEMPLATE_WORDS = re.compile(r"\btemplates?\b", re.I)
# A sentence saying a thing is down, which is not what a thing that is gone
# from Home Assistant is.
_DOWN_WORDS = re.compile(r"\b(?:offline|unavailable|unplugged|unreachable|"
                         r"back online|plug \w+(?: \w+)? back in)\b", re.I)


def _without_words(text: str, pattern) -> str:
    """``text`` less every sentence ``pattern`` matches."""
    if not text:
        return text
    return " ".join(x for x in _SENTENCES.split(text)
                    if not pattern.search(x)).strip()


_CALLER_KINDS = ("automation", "script", "scene")


def _callers_noun(callers: list[dict]) -> str:
    """"4 automations, scripts and scenes", "an automation" — how many
    things still call the entity, by kind, never by name."""
    kinds = [k for k in _CALLER_KINDS if any(c.get("kind") == k
                                             for c in callers)]
    kinds += sorted({str(c.get("kind") or "") for c in callers} - set(kinds)
                    - {""})
    n = len(callers)
    if n == 1:
        kind = kinds[0] if kinds else "automation"
        return ("an " if kind[:1] in "aeiou" else "a ") + kind
    words = [k + "s" for k in kinds] or ["automations"]
    return f"{n} " + _and(words)


def _caller_said(c: dict) -> str:
    """One caller, named once: with how many calls it made when the
    logbook counted them, and with nothing about counting when it did not."""
    calls = c.get("calls")
    return (f"{c['name']} ({c['kind']}, {_calls_said(calls)})"
            if calls is not None else f"{c['name']} ({c['kind']})")


def _name_the_callers(recs: list[dict], dig: dict, title: str, detail: str,
                      fix: str) -> tuple[str, str, str]:
    """A cause citing a line about calls to an unavailable entity names the
    automations, scripts and scenes that made them — never "something you
    set up", which is what a model writes when it was not told.

    The title is the device and how many things still use it ("Hall
    pendant is offline and 4 automations, scripts and scenes still use
    it"), the detail names each of them once, and the fix names them only
    when there are two or fewer: a list of eight in the title, again in the
    detail and a third time in the fix was one card saying one list three
    times."""
    callers, seen, target, gone = [], set(), "", False
    names = dig.get("names") or {}
    for rec in recs:
        for c in rec.get("called_by") or []:
            if c["name"] not in seen:
                seen.add(c["name"])
                callers.append(c)
        if rec.get("called_by") and not target and rec.get("entities"):
            eid = rec["entities"][0]
            target = names.get(eid) or _spoken(eid)
            gone = eid in (rec.get("gone") or ())
    if not callers:
        return title, detail, fix
    listing = ", ".join(_caller_said(c) for c in callers)
    noun = _callers_noun(callers)
    use = "uses" if len(callers) == 1 else "use"
    if gone:
        # Not in Home Assistant at all: what still names it is all that is
        # left of it, and that is the one thing to change (#789).
        rest = _without_words(detail, _VAGUE_RE)
        rest = _without_words(rest, _DOWN_WORDS)
        rest = _without_words(rest, re.compile(
            "|".join(re.escape(c["name"]) for c in callers)))
        detail = (f"{target} is no longer in Home "
                  f"Assistant, and these still try to control it: {listing}."
                  f" {rest}").strip()
        who = (_and([c["name"] for c in callers]) if len(callers) <= 2
               else f"those {noun}")
        fix = (f"Take {target} out of {who}: nothing else of it is left in "
               "Home Assistant.")
        title = textclip.clip(f"{target} no longer "
                              f"exists and {noun} still {use} it", MAX_TITLE)
        return title, detail, fix
    said = f"{target} is unavailable, and these still try to control it: {listing}."
    rest = _without_words(detail, _VAGUE_RE)
    # The model's own sentences naming a caller again are the list said
    # twice: the sentence above names each of them.
    rest = _without_words(rest, re.compile(
        "|".join(re.escape(c["name"]) for c in callers)))
    detail = f"{said} {rest}".strip()
    if len(callers) <= 2:
        who = _and([c["name"] for c in callers])
        fix = (f"Bring {target} back online, or take it out of {who} if it "
               "is gone for good.")
    else:
        fix = (f"Bring {target} back online, or take it out of those "
               f"{noun} if it is gone for good.")
    title = textclip.clip(f"{target} is offline and {noun} still {use} it",
                          MAX_TITLE)
    return title, detail, fix


def _spoken(eid: str) -> str:
    from checks._util import spoken_id  # noqa: PLC0415 — a leaf
    return spoken_id(eid)


def _with_source(logs: list[dict], dig: dict, detail: str) -> str:
    """The detail says what the lines came from — the integration and the
    device — when it does not already."""
    rec = logs[0]
    thing, where = _thing_of(rec, dig), _source_of(rec, dig)
    low = detail.lower()
    if (not thing or thing.lower() in low) and (not where or where.lower() in low):
        return detail
    bits = []
    if where:
        bits.append(where)
    if thing:
        bits.append(f"about {thing}")
    return f"{detail} The lines come from {' '.join(bits)}.".strip()


_DOWN = ("unavailable", "unknown", "")


def _state_words(state: str) -> str:
    return "unavailable" if state in _DOWN else f"“{state}”"


def _own_entities(rec: dict, dig: dict) -> list[str]:
    """The entities a log record is about: those it names, else those on
    the devices it names."""
    named = list(rec.get("entities") or [])
    if named:
        return named
    devices = set(rec.get("devices") or [])
    return sorted(e for e, d in (dig.get("entity_devices") or {}).items()
                  if d in devices)


def _siblings_said(rec: dict, dig: dict) -> tuple[str, int, int]:
    """`(sentence, others, answering)`: how many of the integration's other
    entities answer now, read off tonight's states."""
    domain = str(rec.get("owner") or rec.get("integration") or "")
    states = dig.get("states_now") or {}
    platforms = dig.get("platforms") or {}
    if not domain or not states:
        return "", 0, 0
    mine = set(_own_entities(rec, dig))
    ent_dev = dig.get("entity_devices") or {}
    own_devices = ({ent_dev.get(e) for e in mine}
                   | set(rec.get("devices") or [])) - {None, ""}
    others = [e for e, p in platforms.items() if p == domain
              and e not in mine and e in states
              and ent_dev.get(e) not in own_devices]
    if not others:
        return "", 0, 0
    answering = sum(1 for e in others if str(states.get(e) or "") not in _DOWN)
    where = _source_of(rec, dig) or integration_name(domain, dig)
    if answering == len(others):
        said = (f"the other {len(others)} {where} "
                + ("entity answers" if len(others) == 1 else "entities answer"))
    elif answering == 0:
        said = (f"the other {where} entity does not answer either"
                if len(others) == 1 else
                f"none of the other {len(others)} {where} entities answer "
                "either")
    else:
        said = (f"{answering} of the other {len(others)} {where} entities "
                "answer")
    return said, len(others), answering


def _evidence_said(recs: list[dict], dig: dict) -> str:
    """What brAIn read about a cause's first record, as sentences for its
    detail — or "" when it read nothing that says more than the lines. A
    reading and a count of the integration's other entities that answer
    are evidence, never "what to do": filed as the fix, "the other 3 Roku
    entities answer" gave the reader a number and nothing to do (#2325).
    Never a canned step either: a per-category sentence ("check its
    settings", "restart the router") told people to look at what brAIn had
    already read."""
    rec = recs[0]
    names = dig.get("names") or {}
    if rec["kind"] == "zigbee":
        name = rec.get("name") or "It"
        if not rec.get("available"):
            ago = _ago(rec.get("last_seen_hours"))
            return (f"{name} reads unavailable on the Zigbee network"
                    + (f", last heard {ago}" if ago else "") + ".")
        lqi = rec.get("lqi")
        if isinstance(lqi, (int, float)) and lqi < WEAK_LQI:
            return (f"{name}'s link to the Zigbee network reads {int(lqi)}, "
                    f"under the {WEAK_LQI} where messages start to drop.")
        return _looks_again(rec, dig)
    if rec["kind"] == "zwave":
        name = rec.get("name") or "It"
        stats = rec.get("stats") or {}
        dropped = int(sum(_num(stats.get(k)) for k in
                          ("commandsDroppedTX", "commandsDroppedRX")))
        if rec.get("status") == "dead":
            return f"Z-Wave reads {name} as dead."
        if dropped:
            return f"Z-Wave counts {dropped} dropped commands to {name}."
        return _looks_again(rec, dig)
    if rec["kind"] == "automation":
        plugs = [names.get(e) or e for e in rec.get("switches_off") or []]
        return (f"{rec.get('automation') or 'An automation'} switches off "
                f"{_and(plugs) or 'a Zigbee router'}, which other Zigbee "
                "devices route through.")
    bits = []
    thing = _thing_of(rec, dig)
    states = dig.get("states_now") or {}
    read = [e for e in _own_entities(rec, dig) if e in states]
    if thing and read:
        bits.append(f"{thing} reads {_state_words(str(states[read[0]]))} now")
    siblings, others, answering = _siblings_said(rec, dig)
    if siblings:
        if thing and others and answering == others:
            siblings += f", so the trouble is at {thing}, not the network"
        bits.append(siblings)
    if not bits:
        return _looks_again(rec, dig)
    text = "; ".join(bits)
    return text[0].upper() + text[1:] + "."


def _looks_again(rec: dict, dig: dict) -> str:
    """With nothing read beyond the lines themselves, what brAIn does next
    — a fact about brAIn, never a step it could take itself handed to the
    household."""
    thing = _thing_of(rec, dig) or rec.get("name") or _source_of(rec, dig)
    if not thing:
        return ""
    return (f"brAIn looks at {thing} again tomorrow night and takes this "
            "off when the errors stop.")


def _not_yours(logs: list[dict], dig: dict) -> str:
    """For a cause told to edit a template nothing of the owner's reads:
    where the lines come from, and what brAIn read — sentences for the
    detail, said in place of the step."""
    rec = logs[0]
    thing, where = _thing_of(rec, dig), _source_of(rec, dig)
    said = (f"Nothing you wrote reads {thing}" if thing
            else "Nothing you wrote is behind these lines")
    said += (f": they come from {where}." if where else ".")
    read = _evidence_said(logs, dig)
    return f"{said} {read}".strip()


# Integration names that are also everyday words in a fix ("the sensor",
# "a template") or Home Assistant's own plumbing: never read as naming
# another integration.
_PLAIN_INTEGRATIONS = frozenset({
    "sensor", "binary_sensor", "switch", "light", "template", "automation",
    "script", "scene", "homeassistant", "recorder", "http", "frontend",
    "zha", "zwave_js", "mqtt", "default_config", "history", "logbook",
})


def _own_names(real: list[str], by_id: dict, dig: dict, eid: str) -> set[str]:
    """Everything a cause citing ``real`` may name: its records' entities,
    their names and devices, and the integrations its log lines are from."""
    names = dig.get("names") or {}
    dev_names = dig.get("device_names") or {}
    ent_dev = dig.get("entity_devices") or {}
    own: set[str] = set()
    devices: set[str] = set()
    entities: set[str] = {eid} if eid else set()
    for rid in real:
        rec = by_id[rid]
        own |= {n for n in _names_of(rec) if n}
        entities |= _record_entities(rec)
        devices |= set(rec.get("devices") or [])
        if rec.get("device_id"):
            devices.add(str(rec["device_id"]))
        if rec["kind"] == "zwave":
            devices.add(rid.split(":", 1)[1])
        for key in ("integration", "owner"):
            if rec.get(key):
                own.add(str(rec[key]))
    for e in entities:
        own.add(e)
        if names.get(e):
            own.add(names[e])
        if ent_dev.get(e):
            devices.add(ent_dev[e])
    for dev in devices:
        own |= set(dev_names.get(dev) or [])
    return {n.lower() for n in own if n}


def _house_names(dig: dict, by_id: dict) -> set[str]:
    """Every name a sentence could use for a thing in this house: entity
    ids, friendly names of two words or more, device names, and the
    integrations tonight's log lines came from — less room names, which a
    sentence about anything may say."""
    areas = set(dig.get("area_names") or ())
    out: set[str] = set()
    for eid, friendly in (dig.get("names") or {}).items():
        out.add(eid.lower())
        f = str(friendly or "").strip().lower()
        if len(f.split()) >= 2 and len(f) >= MIN_DEVICE_NAME and f not in areas:
            out.add(f)
    for dev_list in (dig.get("device_names") or {}).values():
        for n in dev_list or []:
            n = str(n).strip().lower()
            if len(n) >= MIN_DEVICE_NAME and n not in areas:
                out.add(n)
    for rec in by_id.values():
        out |= {n.lower() for n in _record_entities(rec)}
        for key in ("name", "automation"):
            n = str(rec.get(key) or "").strip().lower()
            if len(n) >= MIN_DEVICE_NAME and n not in areas:
                out.add(n)
        for key in ("integration", "owner"):
            n = str(rec.get(key) or "").strip().lower()
            if len(n) >= 4 and n not in _PLAIN_INTEGRATIONS:
                out.add(n)
    return out


def _unrelated(text: str, pattern, own: set[str]) -> bool:
    """Whether ``text`` names a thing of this house that is not ``own``.
    Longest name first, so "Kitchen motion" is not read as "Kitchen"."""
    if not text or pattern is None:
        return False
    for match in pattern.finditer(text):
        if match.group(1).lower() not in own:
            return True
    return False


def _names_pattern(names: set[str]):
    names = [n for n in names if n]
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(r"(?<![\w.])(" + alts + r")(?![\w])", re.I)


def _plain_title(rec: dict, dig: dict) -> str:
    """A title naming only what this record is about, for a cause whose own
    title named something else."""
    names = dig.get("names") or {}
    if rec["kind"] == "zigbee":
        return _zigbee_title(rec)
    if rec["kind"] == "zwave":
        return _zwave_title(rec)
    if rec["kind"] == "automation":
        return f"{rec.get('automation') or 'An automation'} switches off a Zigbee router"
    ents = rec.get("entities") or []
    if rec.get("called_by") and ents:
        target = names.get(ents[0]) or ents[0]
        return (f"{_and([c['name'] for c in rec['called_by']])} still "
                f"control {target}, which is unavailable")
    thing = _thing_of(rec, dig)
    where = _source_of(rec, dig)
    if thing and where:
        return f"Errors in the log from {where} about {thing}"
    if thing:
        return f"Errors in the log about {thing}"
    return (f"Errors in the log from {where}" if where
            else f"Errors in the log from {rec.get('logger') or 'Home Assistant'}")


def _hours_said(hours) -> str:
    try:
        h = float(hours)
    except (TypeError, ValueError):
        return ""
    return numfmt.span(h * 3600)


def _zigbee_title(rec: dict) -> str:
    """A Zigbee record's title, from what its record measured (#737):
    offline, not heard from for N hours, or a weak link — never a stock
    verb ("struggling") that the detail beside it may contradict."""
    name = rec.get("name") or "A Zigbee device"
    seen = rec.get("last_seen_hours")
    lqi = rec.get("lqi")
    since = _hours_said(seen) if isinstance(seen, (int, float)) \
        and seen > UNSEEN_HOURS else ""
    # Silent for days is offline, whatever the record's flag says.
    if rec.get("available") is False or (since and seen >= 48):
        return (f"{name} has been offline on the Zigbee network for {since}"
                if since else f"{name} is offline on the Zigbee network")
    if since:
        return f"{name} has not been heard on the Zigbee network for {since}"
    if isinstance(lqi, (int, float)) and lqi < WEAK_LQI:
        return f"{name} has a weak Zigbee link (link quality {round(lqi)})"
    return f"{name} on the Zigbee network"


def _zwave_title(rec: dict) -> str:
    """A Z-Wave record's title from its node status and counters."""
    name = rec.get("name") or ""
    who = f"The Z-Wave device {name}".strip()
    stats = rec.get("stats") or {}
    if rec.get("status") == "dead":
        return f"{who} is marked dead by Z-Wave"
    dropped = int(sum(_num(stats.get(k)) for k in
                      ("commandsDroppedTX", "commandsDroppedRX")))
    if dropped > 0:
        return (f"{who} has dropped {dropped} Z-Wave command"
                + ("" if dropped == 1 else "s"))
    timeouts = int(_num(stats.get("timeoutResponse")))
    if timeouts > 0:
        return (f"{who} did not answer in time {timeouts} time"
                + ("" if timeouts == 1 else "s"))
    return f"{who} on the Z-Wave network"


# A stock verb a model's title puts on a device instead of what was
# measured. Replaced by the record's own title, only for a cause about
# one Zigbee or Z-Wave device (#737).
_STOCK_DEVICE_VERB = re.compile(
    r"\b(?:is |are )?(?:struggling|having (?:some )?(?:trouble|issues|problems)"
    r"|acting up|misbehaving|unhappy|flaky)\b", re.I)


def _measured_title(title: str, recs: list[dict], dig: dict) -> str:
    """``title``, or the measured one when it carries a stock verb and the
    cause is about one mesh device."""
    if not _STOCK_DEVICE_VERB.search(title or ""):
        return title
    mesh = [r for r in recs if r.get("kind") in ("zigbee", "zwave")]
    if len(mesh) != 1 or len(recs) != len(mesh):
        # A cause cites its records most fundamental first (`SYSTEM`): a
        # router gone silent cited before the devices that routed through
        # it is the title's subject, and its record says what it is (#1326).
        if not (recs and recs[0].get("kind") in ("zigbee", "zwave")):
            return title
        mesh = recs[:1]
    return textclip.clip(_plain_title(mesh[0], dig), MAX_TITLE)


def _and(names: list[str]) -> str:
    names = [n for n in names if n]
    return (", ".join(names[:-1]) + " and " + names[-1]
            if len(names) > 1 else (names[0] if names else ""))


def _source_of(rec: dict, dig: dict | None = None) -> str:
    """The integration a log record came from, as a person knows it:
    never its domain."""
    if rec.get("integration_name"):
        return str(rec["integration_name"])
    domain = str(rec.get("owner") or rec.get("integration") or "")
    return integration_name(domain, dig or {}) if domain else ""


def _thing_of(rec: dict, dig: dict) -> str:
    """The device or entity a log record is about, by name, or ""."""
    for dev in rec.get("devices") or []:
        named = (dig.get("device_names") or {}).get(dev) or []
        if named:
            return sorted(named)[0]
    for eid in rec.get("entities") or []:
        return (dig.get("names") or {}).get(eid) or eid
    return ""


def _ago(hours) -> str:
    try:
        h = float(hours)
    except (TypeError, ValueError):
        return ""
    if h < 1:
        return "within the last hour"
    if h < 1.5:
        return "about an hour ago"
    if h < 36:
        return f"about {round(h)} hours ago"
    return f"about {round(h / 24)} days ago"


def _log_said(logs: list[dict], dig: dict, detail: str = "") -> str | None:
    """The sentence a log-error finding owes its reader (#444): what the
    error means, in plain words, how many times and when it last
    happened.

    Never the line itself: a status code, a JSON fragment and a URL are
    the integration developer's words, and a card that pasted them and
    then said the count again in other words said everything twice and
    nothing once. The count is left out when ``detail`` already states it.
    ``None`` when no cited line says anything."""
    from checks.integrations import shown  # noqa: PLC0415 — one wording
    for rec in logs:
        message = shown(str(rec.get("message") or "")).strip()
        if not message:
            continue
        count = int(rec.get("count") or 1)
        when = _ago(rec.get("last_hours_ago"))
        times = "once" if count == 1 else f"{count} times"
        if house_words.says_count(detail, count):
            times = ""
        tail = (f" {times}" if times else "") + (
            f", most recently {when}" if when else "")
        where = _source_of(rec, dig)
        who = where if where else "Home Assistant"
        thing = _thing_of(rec, dig)
        about = f" about {thing}" if thing else ""
        meaning = house_words.known_log_meaning(message)
        return (f"{who} logged an error{about}{tail}"
                + (f": {meaning}." if meaning else "."))
    return None


# Words a fix may use about anything, which say nothing about which error
# it answers.
_GENERIC_FIX_WORDS = frozenset(
    "check restart reload settings devices device services integration home "
    "assistant make sure that this with from then again your open error "
    "errors logs system keep keeps stop stops until after there their them "
    "they will into once look what when have does should could would".split())
_FIX_WORD = re.compile(r"[a-z]{4,}")


def _fix_follows(fix: str, logs: list[dict], dig: dict) -> bool:
    """Whether a fix says something the error it answers is about: a word
    of the logged message, of an entity the message writes out, or of an
    automation or script that made the failing calls (#444)."""
    names = dig.get("names") or {}
    about = []
    for rec in logs:
        about.append(str(rec.get("message") or ""))
        for eid in rec.get("entities") or []:
            about += [eid, str(names.get(eid) or "")]
        for c in rec.get("called_by") or []:
            about.append(str(c.get("name") or ""))
    said = set(_FIX_WORD.findall(" ".join(about).lower()))
    words = set(_FIX_WORD.findall(str(fix or "").lower())) - _GENERIC_FIX_WORDS
    return bool(words & said)


def _brain_reloads(where: str) -> str:
    """The sentence a log cause owes about reloading: brAIn's to do.

    A fix that told the owner to reload an integration handed them the one
    step brAIn can take itself — from the chat, through the same gate as
    any other change — so the step is offered as brAIn's, never assigned."""
    return (f"If it still fails, brAIn can reload {where} for you: ask it "
            "in the chat." if where else
            "If it still fails, brAIn can reload what it reports through for "
            "you: ask it in the chat.")


_RELOAD_WORD = re.compile(r"\breload", re.I)


def _reload_is_brains(fix: str, logs: list[dict], dig: dict) -> str:
    """``fix`` with every sentence telling the owner to reload an
    integration replaced by `_brain_reloads`' one."""
    if not fix or not _RELOAD_WORD.search(fix):
        return fix
    kept = [sent for sent in _SENTENCES.split(fix)
            if not (_RELOAD_WORD.search(sent) and "brAIn" not in sent)]
    if len(kept) == len(_SENTENCES.split(fix)):
        return fix
    where = _source_of(logs[0], dig) if logs else ""
    return " ".join(kept + [_brain_reloads(where)]).strip()


# Prose that blames a thing without naming it. A cause citing a line that
# says what made the calls names them instead.
_VAGUE_RE = re.compile(
    r"\bsomething (?:you|the household|the homeowner|they|somebody) "
    r"(?:have |has )?set up\b|\bwhatever (?:still )?controls?\b", re.I)
# The frontend's words. A cause may use them only when it cites a line the
# frontend (the browser, a dashboard, a card) wrote.
_FRONTEND_WORDS = re.compile(
    r"\b(?:dashboards?|morph|browsers?|frontend|lovelace|custom cards?)\b",
    re.I)


def _from_frontend(rec: dict) -> bool:
    return rec["kind"] == "log" and (
        _is_frontend(rec.get("logger") or "")
        or rec.get("integration") in ("morph", "frontend", "lovelace"))


def _calls_said(calls) -> str:
    if calls is None:
        return "runs not counted"
    return f"{calls} call" + ("" if calls == 1 else "s")


def parse_causes(answer: dict | None, dig: dict) -> dict:
    """`{causes, refused, invented, bundled, rewritten, unrelated}` — only
    causes citing real records, each about one problem.

    `invented` counts ids that were not in the digest at all: a cause can
    survive one of those if it also cites a real record, and the number is
    kept because a run that keeps making ids up is a run worth reading.
    `bundled` counts causes that cited records about another problem as
    well (those records, and the sentences about them, are taken off), and
    `rewritten` the fixes that told the homeowner to edit a template no
    template of theirs could be behind. `unrelated` counts the causes whose
    prose named a device, entity or integration their own records are not
    about: the sentence naming it is taken out of the detail and the fix,
    and a title naming it is replaced by one naming the cause's own record.
    """
    by_id = {r["id"]: r for r in dig.get("records") or []}
    house_names = _house_names(dig, by_id)
    entities: set[str] = set()
    for r in by_id.values():
        entities |= _record_entities(r)
    entity_device = dig.get("entity_device") or {}
    groups = _groups(by_id, entity_device)
    causes_in = (answer or {}).get("causes") if isinstance(answer, dict) else None
    causes, refused, invented = [], 0, 0
    bundled = rewritten = unrelated = unstated = unfollowed = 0
    for raw in causes_in if isinstance(causes_in, list) else []:
        if len(causes) >= MAX_CAUSES:
            break
        if not isinstance(raw, dict):
            refused += 1
            continue
        cited = [str(c) for c in raw.get("records") or [] if isinstance(c, str)]
        real = [c for c in dict.fromkeys(cited) if c in by_id]
        invented += len([c for c in cited if c not in by_id])
        title = textclip.clip(
            re.sub(r"\s+", " ", str(raw.get("title") or "")).strip(), MAX_TITLE)
        if not real or not title:
            refused += 1
            continue
        severity = raw.get("severity")
        eid = str(raw.get("entity_id") or "").strip()
        cited: set[str] = set()
        for r in real:
            cited |= _record_entities(by_id[r])
        # The entity has to be one the cause's OWN records name: a cause
        # about the cellar node is not filed under the landing plug because
        # that plug is somewhere else in tonight's digest.
        eid = eid if eid in entities and eid in cited else ""
        if eid and all(by_id[r]["kind"] == "log" for r in real):
            # A cause about log lines is filed only under what those lines
            # resolve to (`log_subjects`): an entity the run picked from a
            # line of another integration's is a guess (#434).
            platforms = dig.get("platforms") or {}
            allowed: set[str] = set()
            for r in real:
                allowed |= set(log_subjects(by_id[r], platforms,
                                            set(platforms) | entities))
            if eid not in allowed:
                eid = ""
        detail = re.sub(r"\s+", " ", str(raw.get("detail") or "")).strip()
        fix = re.sub(r"\s+", " ", str(raw.get("fix") or "")).strip()
        # What brAIn read about it (`_evidence_said`, `_not_yours`): said in
        # the detail. The fix is a step, or nothing (#2325).
        read = ""
        # One cause, one problem: the one its entity is on, else the one
        # its first (most fundamental) record is evidence of.
        subject = ""
        if eid and entity_device.get(eid):
            dev = entity_device[eid]
            subject = next((g for rid, g in groups.items()
                            if rid.split(":", 1)[-1] == dev
                            or (g == "mesh" and by_id[rid].get("device_id") == dev)
                            or g == f"dev:{dev}"), f"dev:{dev}")
        if not subject or not any(groups.get(r) == subject for r in real):
            # An entity on a device none of the cited records is about says
            # nothing about which of them the cause is.
            subject = next((groups[r] for r in real if r in groups), "")
        others = [r for r in real if r in groups and groups[r] != subject]
        if subject and others:
            real = [r for r in real if r not in others]
            mine: set[str] = set()
            for r in real:
                mine |= _names_of(by_id[r])
            gone: set[str] = set()
            for r in others:
                gone |= _names_of(by_id[r]) - mine
            detail = _without(detail, gone)
            if eid and eid not in mine:
                eid = ""
            bundled += 1
        logs = [by_id[r] for r in real if by_id[r]["kind"] == "log"]
        if (logs and any(r.get("referenced_by_you") is False for r in logs)
                and not any(r.get("referenced_by_you") for r in logs)
                and not any(by_id[r]["kind"] == "automation" for r in real)
                and (_TEMPLATE_WORDS.search(fix)
                     or _TEMPLATE_WORDS.search(detail))):
            # Nothing the homeowner wrote refers to what the line is about,
            # so "edit the template" sends them looking for a template
            # that is not theirs. The integration is the source.
            kept = [s for s in _SENTENCES.split(detail)
                    if not _TEMPLATE_WORDS.search(s)]
            detail = " ".join(kept).strip()
            read = _not_yours(logs, dig)
            fix = ""
            rewritten += 1
        # A cause names only what its own records are about. A fix telling
        # somebody to reload an integration entry none of them came from,
        # or a title about a sensor its template never reads, is a sentence
        # about another problem — `bundled`'s rule for prose.
        own = _own_names(real, by_id, dig, eid)
        pattern = _names_pattern(house_names | own)
        touched = False
        for field in ("detail", "fix"):
            value = detail if field == "detail" else fix
            kept = [sent for sent in _SENTENCES.split(value)
                    if not _unrelated(sent, pattern, own)]
            if len(kept) != len(_SENTENCES.split(value)) and value:
                touched = True
                value = " ".join(kept).strip()
                if field == "detail":
                    detail = value
                else:
                    fix = value
        if _unrelated(title, pattern, own):
            title = textclip.clip(_plain_title(by_id[real[0]], dig), MAX_TITLE)
            touched = True
        if not any(_from_frontend(by_id[r]) for r in real):
            # The dashboard, a card, the browser: the frontend's own
            # words, about a cause none of whose lines the frontend wrote.
            detail = _without_words(detail, _FRONTEND_WORDS)
            kept_fix = _without_words(fix, _FRONTEND_WORDS)
            touched = touched or kept_fix != fix
            fix = kept_fix
            if _FRONTEND_WORDS.search(title):
                title = textclip.clip(_plain_title(by_id[real[0]], dig),
                                      MAX_TITLE)
                touched = True
        if touched:
            unrelated += 1
        title, detail, fix = _name_the_callers(
            [by_id[r] for r in real], dig, title, detail, fix)
        title = _measured_title(title, [by_id[r] for r in real], dig)
        title, detail, fix = (plain_slugs(title, dig), plain_slugs(detail, dig),
                              plain_slugs(fix, dig))
        only_logs = bool(logs) and len(logs) == len(real)
        if logs:
            # The run's own sentences that paste a line, a status code or
            # JSON go: `_log_said` says what the error means.
            detail = house_words.without_log_text(detail)
        said = _log_said(logs, dig, detail) if logs else ""
        if only_logs and said is None:
            # A finding about log errors that cannot say what the error
            # was is a card with nothing in it (#444): held back, counted.
            unstated += 1
            continue
        if logs and fix:
            # A step asking somebody to check what brAIn read (a power
            # state, a connection, a log) goes, and so does one blaming
            # the router or DNS while the integration's other devices
            # answer: the fault is at the one that does not.
            fix = house_words.without_self_checks(fix)
            _said, others, answering = _siblings_said(logs[0], dig)
            if others and answering:
                fix = house_words.without_network_blame(fix)
        if only_logs and fix and not _fix_follows(fix, logs, dig):
            # A fix that says nothing the error is about ("restart it on
            # its dock" under a cloud error) goes: no step is better than
            # a step about something else.
            fix = ""
            unfollowed += 1
        if not fix and not read:
            # A run that wrote no fix, or one whose every sentence was about
            # another problem: what brAIn read about it goes in the detail
            # and the fix stays empty — never a canned step (#342's floor,
            # without its stock sentences), never a reading or a count of
            # the integration's other entities in the step's place (#2325).
            read = _evidence_said(logs or [by_id[real[0]]], dig)
        if only_logs:
            # Reloading an integration is a step brAIn takes, not one it
            # hands the owner (`_brain_reloads`).
            fix = _reload_is_brains(fix, logs, dig)
        if said:
            detail = f"{detail} {said}".strip()
        if read and read.lower() not in detail.lower():
            detail = f"{detail} {read}".strip()
        if logs:
            detail = _with_source(logs, dig, detail)
        causes.append({
            "title": title,
            "detail": textclip.shorten(detail, MAX_DETAIL),
            "fix": textclip.shorten(fix, MAX_FIX),
            "severity": severity if severity in SEVERITIES else "warning",
            "records": real,
            "anchor": real[0],
            "entity_id": eid,
        })
    return {"causes": causes, "refused": refused, "invented": invented,
            "bundled": bundled, "rewritten": rewritten,
            "unrelated": unrelated, "unstated": unstated,
            "unfollowed": unfollowed}


# ---------------------------------------------------------------------------
# A passing error is not a problem
# ---------------------------------------------------------------------------
#
# The log keeps what happened around a restart — a cloud reconnect, a
# Bluetooth drop, a Cast retry, an add-on coming back — and a run reading
# it at night filed each as "needs you" while every entity the integration
# provides was working when somebody read the card. So before a log cause
# is filed the house is asked as it is NOW (`digest`'s `health`): a cause
# is filed only when the integration's things are down, the error is still
# being logged in the latest window, and it has gone on for hours. Anything
# else is held, and why goes on the decision trail. "Could not look" holds
# nothing: an unread state list keeps the cause.

# The latest window: an error last logged longer ago than this has stopped.
PERSIST_H = 2.0
# How long a thing must have been failing before the log about it is filed.
BROKEN_H = 3.0
ENTRY_FAILED_STATES = ("setup_error", "setup_retry")


# How far back a media player's own history is read, how many players at
# most, and the longest it may have been gone after an off and still be
# "asleep" rather than gone (#612).
SLEEP_HISTORY_H = 7 * 24
MAX_SLEEP_CHECKS = 20
ASLEEP_MAX_H = 72.0
_OFF_STATES = frozenset({"off", "standby"})
_GONE_STATES = frozenset({"unavailable"})
_NO_WORD = frozenset({"unknown", "", "none"})


def sleeps_when_off(series, now: float) -> bool:
    """Whether a media player's unavailable now is it being switched off.

    ``series`` is its raw history, ``[[stamp, state], ...]`` oldest first.
    True only when the stretch it is in now began straight after an off
    (or standby), has lasted under `ASLEEP_MAX_H`, and an earlier stretch
    that began after an off ended on the next power-on — the TV has shown
    it comes back. Unavailable out of a playing or on state, a first ever
    drop, or a long absence is a thing that is gone, and stays a finding."""
    from checks._util import parse_ts
    points = []
    for row in series or ():
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        ts = parse_ts(row[0])
        word = str(row[1] or "").lower()
        if ts is None or word in _NO_WORD:
            continue
        if points and points[-1][1] == word:
            continue
        points.append((ts, word))
    if not points or points[-1][1] not in _GONE_STATES:
        return False
    if now - points[-1][0] > ASLEEP_MAX_H * 3600:
        return False
    if len(points) < 2 or points[-2][1] not in _OFF_STATES:
        return False
    # An earlier off -> unavailable -> on: it came back when turned on.
    for i in range(1, len(points) - 2):
        if (points[i][1] in _GONE_STATES and points[i - 1][1] in _OFF_STATES
                and points[i + 1][1] not in _GONE_STATES | _OFF_STATES):
            return True
    return False


def _judge_log(rec: dict, dig: dict) -> tuple[str, str] | None:
    """`(kind, reason)` when this log record is no problem to file now, or
    None when it is one — or is not a record this can judge."""
    logger = str(rec.get("logger") or "")
    domain = str(rec.get("owner") or rec.get("integration") or "")
    if rec.get("called_by"):
        # "It is unavailable, and these still try to control it" is a claim
        # about the house now: read it again. Every entity the line names
        # answering means the calls work, whatever the log last said.
        health = dig.get("health") or {}
        known = [health[e] for e in rec.get("entities") or [] if e in health]
        if known and all(h.get("state") not in _DOWN for h in known):
            return ("transient", "everything the failed calls were aimed "
                    + "at answers now")
        return None
    if (domain in RULE_DOMAINS or _from_frontend(rec)
            or (not domain and logger.startswith("homeassistant"))):
        # Calls to a missing entity, an automation's or a template's error,
        # the browser: somebody's own configuration, which no reconnect
        # puts right.
        return None
    name = _source_of(rec, dig) or logger or "what logs them"
    if domain and any(st in ENTRY_FAILED_STATES for st in
                      (dig.get("entry_states") or {}).get(domain) or ()):
        return ("claimed", f"{name} did not finish setting up: brAIn's "
                "check for that reports it, and brAIn's overnight healing "
                "reloads it when self-healing is on")
    last = rec.get("last_hours_ago")
    persisting = isinstance(last, (int, float)) and last <= PERSIST_H
    since = _ago(last) or "a while ago"
    platforms = dig.get("platforms") or {}
    subject = list(rec.get("entities") or []) or (
        [e for e, p in platforms.items() if p == domain] if domain else [])
    if subject and not (dig.get("available") or {}).get("states"):
        return None
    health = dig.get("health") or {}
    known = [health[e] for e in subject if e in health]
    if known:
        known = [{**health[e], "entity": e} for e in subject if e in health]
        down = [h for h in known if h.get("state") == "unavailable"]
        if not down:
            return ("transient", f"everything {name} provides is working "
                    f"now; the errors were last logged {since}")
        asleep = dig.get("asleep") or {}
        if all(asleep.get(h.get("entity", "")) for h in down):
            names = dig.get("names") or {}
            players = _and([names.get(h["entity"]) or _spoken(h["entity"])
                            for h in down][:3])
            one = len(down) == 1
            return ("transient", f"{players} {'goes' if one else 'go'} off "
                    "the network when switched off: "
                    f"{'it' if one else 'they'} went unavailable after being "
                    "turned off, and came back each time "
                    f"{'it was' if one else 'they were'} turned on")
        if not persisting:
            return ("transient", f"nothing from {name} has been logged since "
                    f"{since}, so the log is not what this is")
        down_for = max(float(h.get("since_h") or 0) for h in down)
        if down_for < BROKEN_H:
            return ("transient", f"{name} has been failing for under "
                    f"{BROKEN_H:g} hours; brAIn looks again next night")
        return None
    # Nothing of its own to ask: the log is all there is.
    if not persisting:
        return ("transient", f"nothing from {name} has been logged since "
                f"{since}")
    lasted = rec.get("lasted_hours")
    if isinstance(lasted, (int, float)) and lasted < BROKEN_H:
        return ("transient", f"{name} logged a burst of errors that has "
                f"lasted under {BROKEN_H:g} hours")
    return None


# A configuration that did not load (#723): "Invalid config", a template
# that would not parse. One such line became a serious "cannot load because
# of a typo at <file>, line <n>" while the sensor it named existed and
# reported, and the error was never logged again. So before one is filed
# the house is asked two things: is what the line names unavailable or
# missing NOW, and did the error come back after it last (re)loaded — more
# than one occurrence, and nothing of it reporting since the last one. A
# thing that reports now holds the cause (`transient`); a cause that cannot
# be confirmed is filed as information with no file and no line
# (`_downgraded`); only both confirmed files as the run wrote it.
_LOAD_FAILED_RE = re.compile(
    r"\binvalid config\b|\b(?:failed|unable|could not|cannot|can't)\s+"
    r"(?:to\s+)?(?:load|set ?up|parse)\b|\berror (?:loading|while parsing|"
    r"parsing)\b|\btemplate ?syntax ?error\b|\bsyntax error\b|\btypo\b",
    re.I)
_NOT_ENTITY_SUFFIX = frozenset({"yaml", "yml", "py", "json", "txt", "conf",
                                "log", "md", "toml", "db", "sh"})


def _config_record(rec: dict) -> bool:
    """A line about the owner's own configuration: Core's config loader or
    helpers, a template, an automation or a script — never an integration
    whose setup failed, which `sys.entry_failed` answers."""
    logger = str(rec.get("logger") or "")
    domain = str(rec.get("owner") or rec.get("integration") or "")
    return (logger.startswith(("homeassistant.config",
                               "homeassistant.helpers"))
            or domain in RULE_DOMAINS
            or bool(re.search(r"\binvalid config\b",
                              str(rec.get("message") or ""), re.I)))


def _load_failure(recs: list[dict], cause: dict) -> bool:
    if not recs or any(r.get("kind") != "log" or not _config_record(r)
                       for r in recs):
        return False
    words = " ".join([str(r.get("message") or "") for r in recs]
                     + [str(cause.get(k) or "") for k in ("title", "detail")])
    return bool(_LOAD_FAILED_RE.search(words))


def _load_named(recs: list[dict]) -> list[str]:
    """The entities load-failure lines name: those the house has, and ids
    written out in the line that it does not (a sensor that never loaded
    is not in the registry) — never a file name."""
    out: list[str] = []
    for rec in recs:
        for eid in list(rec.get("entities") or []) + [
                m.group(1) for m in _ID_IN_TEXT.finditer(
                    str(rec.get("message") or ""))]:
            if (eid.rsplit(".", 1)[-1] not in _NOT_ENTITY_SUFFIX
                    and eid not in out):
                out.append(eid)
    return out


def _judge_load_error(recs: list[dict], dig: dict) -> tuple[str, str]:
    """``("transient", why)``, ``("downgrade", why)`` or ``("", "")`` for a
    load-failure cause (above)."""
    named = _load_named(recs)
    health = dig.get("health") or {}
    known = set((dig.get("names") or {}).keys())
    names = dig.get("names") or {}
    reporting = [e for e in named
                 if e in health and health[e].get("state") not in _DOWN]
    if named and len(reporting) == len(named):
        who = _and([names.get(e) or _spoken(e) for e in reporting][:3])
        return ("transient", f"{who} reports a state now, so it loaded; the "
                + "error was not about anything that is failing")
    failing = [e for e in named if e not in reporting
               and (e not in known or (health.get(e) or {}).get("state", "")
                    in _DOWN)]
    if not failing:
        return ("downgrade", "the line names nothing brAIn can see failing")
    count = max(int(r.get("count") or 1) for r in recs)
    last = min(float(r.get("last_hours_ago") or 0) for r in recs)
    since = [float(health[e].get("since_h")) for e in failing
             if e in health and isinstance(health[e].get("since_h"),
                                           (int, float))]
    if count < 2 or any(s < last for s in since):
        return ("downgrade", "the error has not come back since it was "
                + "last loaded")
    return ("", "")


def _downgraded(cause: dict) -> dict:
    """A load failure brAIn could not confirm: information, and no file
    path or line number in what a person reads."""
    out = dict(cause)
    out["severity"] = "info"
    for key in ("title", "detail", "fix"):
        out[key] = house_words.without_files(str(out.get(key) or ""))
    return out


def hold_transient(causes: list[dict], dig: dict,
                   now: float) -> tuple[list[dict], list[dict]]:
    """`(kept, held)`. A cause made only of log records every one of which
    `_judge_log` holds is held, as `{cause, kind, reason}`; anything else —
    a mesh record, a Z-Wave node, an automation, a log line that is a real
    problem now — is kept as it was."""
    by_id = {r["id"]: r for r in dig.get("records") or []}
    kept, held = [], []
    for cause in causes:
        recs = [by_id[r] for r in cause.get("records") or [] if r in by_id]
        if not recs or any(r["kind"] != "log" for r in recs):
            kept.append(cause)
            continue
        if _load_failure(recs, cause):
            kind, reason = _judge_load_error(recs, dig)
            if kind == "transient":
                held.append({"cause": _downgraded(cause), "kind": kind,
                             "reason": textclip.clip(reason, 300)})
            else:
                kept.append(_downgraded(cause) if kind else cause)
            continue
        verdicts = [_judge_log(r, dig) for r in recs]
        if any(v is None for v in verdicts):
            kept.append(cause)
            continue
        claimed = [v for v in verdicts if v[0] == "claimed"]
        kind, reason = (claimed or verdicts)[0]
        held.append({"cause": cause, "kind": kind,
                     "reason": textclip.clip(reason, 300)})
    return kept, held


def set_aside_broken(causes: list[dict], dig: dict, faulty: dict, *,
                     device_class=None, note=None) -> list[dict]:
    """``causes`` less every one about a sensor the owner called broken
    (#788): its subject (the model's entity, else the one its records are
    about, `subject_of`) answered by `corrections.broken_answer` — the one
    helper the device checks and the Resident read, so its floors come
    first (a leak or smoke sensor, a lock, an alarm, the protected list)
    and only the wording that already finishes a device counts. The helper
    writes the trail entry for each cause it drops, through ``note`` when
    given."""
    if not faulty:
        return list(causes)
    import corrections  # noqa: PLC0415 — it imports the stores
    kept = []
    for cause in causes:
        subject = (str(cause.get("entity_id") or "")
                   or subject_of(cause.get("records") or [], dig))
        said = corrections.broken_answer(
            subject, SOURCE, faulty=faulty,
            device_class=device_class(subject) if device_class and subject
            else "", note=note) if subject else ""
        if not said:
            kept.append(cause)
    return kept


def trail_rows(held: list[dict]) -> list[dict]:
    """The decision trail's rows for the causes `hold_transient` held."""
    out = []
    for h in held:
        cause = h["cause"]
        out.append({"kind": h["kind"], "subject": cause.get("entity_id") or "",
                    "reason": h["reason"], "text": cause.get("title") or "",
                    "source": SOURCE, "check": "",
                    "entities": [cause["entity_id"]] if cause.get("entity_id")
                    else []})
    return out


# ---------------------------------------------------------------------------
# Rows for the findings store, and the anchors that keep their text stable
# ---------------------------------------------------------------------------

def load(path: str | None = None) -> dict:
    path = path or STORE
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {"anchors": {}, "last": None}
    except (OSError, ValueError):
        return {"anchors": {}, "last": None, "unreadable": True}
    if not isinstance(data, dict):
        return {"anchors": {}, "last": None, "unreadable": True}
    anchors = data.get("anchors") if isinstance(data.get("anchors"), dict) else {}
    memo = data.get("explained") if isinstance(data.get("explained"), dict) else {}
    return {"anchors": anchors, "last": data.get("last"), "explained": memo}


def save(state: dict, path: str | None = None) -> None:
    anchors = state.get("anchors") or {}
    if len(anchors) > MAX_ANCHORS:
        keep = sorted(anchors, key=lambda k: anchors[k].get("at", 0))[-MAX_ANCHORS:]
        anchors = {k: anchors[k] for k in keep}
    atomic_write.write_json(path or STORE,
                            {"anchors": anchors, "last": state.get("last"),
                             "explained": state.get("explained") or {}})


def rows(causes: list[dict], dig: dict, state: dict,
         now: float) -> list[dict]:
    """Findings-store rows, one per cause, with the cited records as their
    evidence and the text reused by anchor."""
    by_id = {r["id"]: r for r in dig.get("records") or []}
    anchors = state.setdefault("anchors", {})
    out = []
    for cause in causes:
        # The model's entity when it named one the records hold; otherwise
        # the one the cited records are about (`subject_of`) — a cause
        # with no entity could not fold, be corrected per entity, or match
        # the To Do item somebody moved it to.
        entity = cause["entity_id"] or subject_of(cause["records"], dig)
        known = anchors.get(cause["anchor"])
        if not (isinstance(known, dict) and known.get("text")) and entity:
            # A new anchor about an entity an earlier cause was filed under
            # is that cause cited from another record: the same text, so
            # the row it already has is refreshed rather than a second
            # filed beside it (or folded into it and then cleared by the
            # pass that refiled it).
            known = next((v for v in anchors.values() if isinstance(v, dict)
                          and v.get("entity") == entity and v.get("text")),
                         None)
        text = known["text"] if isinstance(known, dict) and known.get("text") \
            else cause["title"]
        # A title reused from an earlier night was written before the
        # integration had a name here.
        text = plain_slugs(text, dig)
        # What the card stands on, by the identity an owner's reason on it
        # explains (`explained`).
        reach = dig.get("reach") or {}
        explains = sorted({k for r in cause["records"] if r in by_id
                           for k in explain_keys(by_id[r], reach.get(r, ""))})
        anchors[cause["anchor"]] = {"text": text, "at": int(now),
                                    "entity": entity,
                                    **({"explains": explains[:16]}
                                       if explains else {})}
        evidence = [{"entity": rid, "value": textclip.clip(
                         _record_label(by_id[rid]), 120),
                     "when": ""} for rid in cause["records"][:8]]
        # A cause every cited line of which is one integration's, filed
        # under that integration's stand-in rather than under anything a
        # line names, is about the integration as a whole: it says so, so
        # it is the same card as another check's row about that outage.
        wide = dig.get("wide") or {}
        domains = {wide.get(r) for r in cause["records"]}
        integration = (next(iter(domains)) if not cause["entity_id"]
                       and len(domains) == 1 and None not in domains else "")
        # The entities the cause is about, for the sweep that takes a row
        # off once every one of them is reporting again (#441): the
        # evidence names records, not entities.
        about: list[str] = []
        for rid in cause["records"]:
            for e in sorted(_record_entities(by_id[rid])):
                if e not in about:
                    about.append(e)
        out.append({
            "text": text,
            "detail": cause["detail"] or cause["title"],
            "fix": cause["fix"],
            "severity": cause["severity"],
            "fixable": False,
            "entity_id": entity,
            "source": SOURCE,
            "source_title": SOURCE_TITLE,
            "kind": "problem",
            "claim": cause["title"],
            "evidence": evidence,
            **({"integration": integration} if integration else {}),
            **({"about": about[:8]} if about else {}),
        })
    return out


def keep_keys(open_rows: list[dict], state: dict, available: dict,
              reported: set[str] | frozenset = frozenset()) -> set[str]:
    """The texts this pass may NOT clear: rows whose anchor lives in a
    source that did not answer tonight. 'I could not look' at the mesh is
    not the mesh having healed. Nor may it clear a row about an entity it
    reported again (``reported``): a cause in new words about the same
    entity folds into the row already there (`findings_store`'s subject
    fold), and the row it folded into is the one still being reported."""
    import findings_store
    by_text = {findings_store.normalize(v.get("text", "")): k
               for k, v in (state.get("anchors") or {}).items()
               if isinstance(v, dict)}
    family = {"log": "log", "zha": "zha", "zw": "registry", "auto": "zha"}
    keep = set()
    for row in open_rows:
        key = findings_store.normalize(row.get("text", ""))
        if row.get("entity_id") and row["entity_id"] in reported:
            keep.add(key)
            continue
        anchor = by_text.get(key, "")
        source = family.get(anchor.split(":", 1)[0], "log")
        if not available.get(source):
            keep.add(key)
    return keep


__all__ = ["SCHEMA", "SOURCE", "SYSTEM", "collect", "digest", "explain_key",
           "explained", "frame",
           "hold_transient", "integration_of", "keep_keys", "load",
           "parse_causes", "read_user_text", "rows", "save",
           "set_aside_broken", "subject_of",
           "trail_rows", "worth_a_run"]
