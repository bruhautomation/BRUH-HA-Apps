#!/usr/bin/env python3
"""What Home Assistant exposes to Assist, applied to voice.

Home Assistant has a switch on every entity — Settings → Voice assistants
→ Expose — and until 2.3 it had no effect on brAIn: the conversation entity
handed voice an area map of every controllable entity in the house and an
MCP server that would read or act on any of them, so un-exposing the front
door lock did nothing a person could see. That is a real surprise for an
integration that registers itself as a voice assistant, and the design
page names it as one.

This is the one implementation of the answer, read by three processes
that cannot import each other's copies: the worker pool and the classic
listener filter the area map through `filter_map`, and the MCP server
launched for a voice turn (`BRAIN_EXPOSED_ONLY=1`) refuses to read or act
on anything `is_exposed` says no to. One module, one rule.

**The rule is Home Assistant's own, not one invented here.** The
`homeassistant/expose_entity/list` command names only the entities that
ARE exposed: one a person switched off is left out of it, exactly like one
nothing has settled a setting on. So a setting is read where it is kept —
an entity's own registry options, and for an entity with no registry entry
Core's store — and only an entity with no setting at all gets the default
Core applies: expose new entities of a dozen domains, plus the sensors of a
few device classes, never anything hidden or with an entity category. The
lists below are copied from Core's `exposed_entities.py` so an entity
nothing has settled yet is answered the way Core would answer it. An
explicit setting always wins over the default.

**A snapshot that could not be read fails closed.** The map is emptied
and the log says why, acting is refused, and an agent set to Whole house is
the switch that ends it — a voice command refused with a sentence is
better than one that reaches an unexposed lock because a WebSocket was
down at the moment it was asked.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time

log = logging.getLogger("brain.exposed")

CACHE_FILE = os.environ.get(
    "BRAIN_EXPOSED_CACHE",
    os.path.join(os.environ.get("BRAIN_SHARED_DIR", "/config/.brain"),
                 "cache", "exposed_entities.json"))
# How long a snapshot is served before it is refreshed. Exposure changes
# when a person flips a switch in Settings, which is rare, and a stale
# minute costs one voice turn seeing the old answer.
TTL_S = 60.0
ASSISTANT = "conversation"

# Core's `DEFAULT_EXPOSED_DOMAINS`, `DEFAULT_EXPOSED_BINARY_SENSOR_DEVICE_CLASSES`
# and `DEFAULT_EXPOSED_SENSOR_DEVICE_CLASSES`. A lock and a script are
# deliberately not in the first: Core does not expose one to Assist unless
# somebody says so.
DEFAULT_EXPOSED_DOMAINS = frozenset({
    "climate", "cover", "fan", "humidifier", "light", "media_player",
    "scene", "switch", "todo", "vacuum", "water_heater",
})
DEFAULT_EXPOSED_BINARY_SENSOR_CLASSES = frozenset({
    "door", "garage_door", "lock", "motion", "opening", "presence", "window",
})
DEFAULT_EXPOSED_SENSOR_CLASSES = frozenset({
    "aqi", "carbon_dioxide", "carbon_monoxide", "humidity", "pm10", "pm25",
    "temperature", "volatile_organic_compounds",
})
# Core's `CLOUD_NEVER_EXPOSED_ENTITIES`.
NEVER_EXPOSED = frozenset({"group.all_locks"})
ENTITY_ID_RE = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
STORAGE_DIR = os.environ.get("BRAIN_HA_STORAGE_DIR", "/config/.storage")


def default_exposed(entity_id: str, *, expose_new: bool,
                    hidden: bool = False, category: str | None = None,
                    device_class: str | None = None) -> bool:
    """Core's answer for an entity nothing has settled a setting on."""
    if not expose_new or hidden or category:
        return False
    domain = str(entity_id).split(".", 1)[0]
    if domain in DEFAULT_EXPOSED_DOMAINS:
        return True
    if domain == "binary_sensor":
        return device_class in DEFAULT_EXPOSED_BINARY_SENSOR_CLASSES
    if domain == "sensor":
        return device_class in DEFAULT_EXPOSED_SENSOR_CLASSES
    return False


def own_setting(row, assistant: str = ASSISTANT) -> bool | None:
    """What a person (or Core's own agent) settled for a registry entity, or
    None when nothing has been."""
    options = row.get("options") if isinstance(row, dict) else None
    own = options.get(assistant) if isinstance(options, dict) else None
    said = own.get("should_expose") if isinstance(own, dict) else None
    return said if isinstance(said, bool) else None


def stored_settings(assistant: str = ASSISTANT) -> dict[str, bool] | None:
    """The settings of the entities that have no registry entry, from Core's
    own store: no command gives them back once they are off. Core writes the
    file ten seconds after a change, so the live list wins over a True here.
    `{}` when there is no file (nothing was ever settled), None when there is
    one that cannot be read.
    """
    try:
        with open(os.path.join(STORAGE_DIR, "homeassistant.exposed_entities"),
                  encoding="utf-8") as fh:
            rows = json.load(fh)["data"].get("exposed_entities") or {}
        return {str(eid): said for eid, row in rows.items()
                if isinstance(said := ((row.get("assistants") or {})
                                       .get(assistant) or {}).get("should_expose"), bool)}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def snapshot(ws) -> dict:
    """Read the exposure out of Core over `ws(payload) -> result`.

    `ws` is the caller's own WebSocket command (the MCP server's
    `_ws_command`, or `_default_ws` below for the CLI), so the handshake
    is not written down a third time. Raises on anything that stops it
    answering, because a half-read exposure is the one answer worse than
    none.
    """
    listed = ws({"type": "homeassistant/expose_entity/list"})
    new = ws({"type": "homeassistant/expose_new_entities/get",
              "assistant": ASSISTANT})
    registry = ws({"type": "config/entity_registry/list"})
    if not isinstance(listed, dict) or "exposed_entities" not in listed:
        raise ValueError(f"expose_entity/list answered {str(listed)[:120]}")
    if not isinstance(new, dict) or "expose_new" not in new:
        raise ValueError(f"expose_new_entities/get answered {str(new)[:120]}")
    if not isinstance(registry, list):
        raise ValueError(f"entity_registry/list answered {str(registry)[:120]}")
    explicit: dict[str, bool] = {}
    for eid, settings in (listed.get("exposed_entities") or {}).items():
        if isinstance(settings, dict) and ASSISTANT in settings:
            explicit[str(eid)] = bool(settings[ASSISTANT])
    expose_new = bool(new["expose_new"])
    exposed: list[str] = []
    hidden: list[str] = []
    seen: set[str] = set()
    for row in registry:
        if not isinstance(row, dict) or not row.get("entity_id"):
            continue
        eid = str(row["entity_id"])
        seen.add(eid)
        if eid in NEVER_EXPOSED:
            hidden.append(eid)
            continue
        settled = explicit.get(eid, own_setting(row))
        if settled is not None:
            (exposed if settled else hidden).append(eid)
            continue
        yes = default_exposed(
            eid, expose_new=expose_new,
            hidden=bool(row.get("hidden_by")),
            category=row.get("entity_category"),
            device_class=row.get("device_class") or row.get("original_device_class"))
        (exposed if yes else hidden).append(eid)
    stored = stored_settings()
    for eid in explicit.keys() | (stored or {}).keys():
        if eid not in seen:
            (exposed if explicit.get(eid) else hidden).append(eid)
    return {"at": time.time(), "expose_new": expose_new,
            "stored_read": stored is not None,
            "exposed": sorted(exposed), "hidden": sorted(hidden)}


def is_exposed(entity_id: str, snap: dict | None) -> bool:
    """Whether voice may see this entity, off a snapshot.

    An id the snapshot never met is an entity with no registry entry —
    a YAML sensor without a `unique_id` — that nothing settled, and gets
    Core's domain default with no device class to consult, which is what
    Core does for one too; when Core's store could not be read, whether it
    was switched off is not known and the answer is no. A missing snapshot
    answers **no** for everything: fail closed. So does anything that is not
    an entity id in full: `light.x/../lock.front` starts like a light and,
    put into an address, is the lock.
    """
    if not isinstance(snap, dict):
        return False
    eid = str(entity_id or "").strip().lower()
    if not ENTITY_ID_RE.fullmatch(eid):
        return False
    if eid in snap.get("_exposed_set", ()) or eid in set(snap.get("exposed") or ()):
        return True
    if eid in snap.get("_hidden_set", ()) or eid in set(snap.get("hidden") or ()):
        return False
    return default_exposed(eid, expose_new=bool(
        snap.get("expose_new") and snap.get("stored_read", True)))


def index(snap: dict | None) -> dict | None:
    """The snapshot with its two lists as sets, for a caller asking often."""
    if not isinstance(snap, dict):
        return None
    out = dict(snap)
    out["_exposed_set"] = frozenset(str(e).lower() for e in snap.get("exposed") or ())
    out["_hidden_set"] = frozenset(str(e).lower() for e in snap.get("hidden") or ())
    return out


def load(path: str = CACHE_FILE, max_age: float | None = None) -> dict | None:
    """The cached snapshot, or None when there is none or it is too old."""
    try:
        with open(path, encoding="utf-8") as fh:
            snap = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(snap, dict) or not isinstance(snap.get("exposed"), list):
        return None
    if max_age is not None:
        try:
            if time.time() - float(snap.get("at") or 0) > max_age:
                return None
        except (TypeError, ValueError):
            return None
    return index(snap)


def _write_cache(snap: dict, path: str) -> None:
    """The snapshot into the cache, through a scratch name only this call
    holds: threads and processes write it side by side. Raises OSError."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".",
                               suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(snap, fh)
        os.chmod(tmp, 0o644)        # mkstemp's is owner-only; others read it
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def refresh(ws, path: str = CACHE_FILE) -> dict:
    """Read Core and write the cache; raises when Core could not be read.

    A cache that could not be written costs the next caller a read. What
    Core just said is still what Core said, so it is returned."""
    snap = snapshot(ws)
    try:
        _write_cache(snap, path)
    except OSError as exc:
        log.warning("exposure: could not keep Home Assistant's answer: %s", exc)
    return index(snap)


# One reader of Core at a time in this process; whoever waited finds the
# answer in the cache.
_REFRESH_LOCK = threading.Lock()


def load_or_refresh(ws, path: str = CACHE_FILE, max_age: float = TTL_S) -> dict | None:
    """A fresh-enough cached snapshot, else one read now; None when neither."""
    snap = load(path, max_age)
    if snap is not None:
        return snap
    with _REFRESH_LOCK:
        snap = load(path, max_age)
        if snap is not None:
            return snap
        try:
            return refresh(ws, path)
        except Exception as exc:  # noqa: BLE001 — the caller reads None as "fail closed"
            log.warning("exposure: could not read Home Assistant: %s", exc)
            return None


def filter_map(text: str, snap: dict | None) -> str:
    """The area map with every unexposed entity taken out.

    The map is `Name: id, id, id` lines; a line left with no ids is
    dropped, because an area with nothing voice may touch is a word that
    invites a command about it. A missing snapshot empties the map: an
    empty map and a map of things voice will then be refused are two
    answers, and only the first sends the model to say it cannot see it.
    """
    if snap is None:
        return ""
    out = []
    for line in str(text or "").splitlines():
        if ":" not in line:
            continue
        name, _sep, rest = line.partition(":")
        ids = [i.strip() for i in rest.split(",") if i.strip()]
        kept = [i for i in ids if is_exposed(i, snap)]
        if kept:
            out.append(f"{name}: {', '.join(kept)}")
    return "\n".join(out) + ("\n" if out else "")


def _default_ws():
    """The MCP server's own WebSocket command, imported from beside this.

    The handshake lives in `ha_mcp_server._ws_command` and is not copied
    here: `/opt/scripts` and `/opt/ha-mcp-server` are siblings in the
    image exactly as `brain/scripts` and `brain/ha-mcp-server` are in the
    repository, so the relative path holds in both.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "ha-mcp-server"))
    import ha_mcp_server  # noqa: PLC0415
    return ha_mcp_server._ws_command


# What an agent is told about its own reach. A voice agent that was never
# told meets the exposure gate as a dead end ("I can't access that sensor")
# and then finds its way round it the moment somebody says "use brAIn" —
# so it neither knew what it could do nor what it must not. One sentence
# per switch, composed from the same two switches the gate and the tool
# scoping read, and written HERE because this is the module the worker
# pool, the classic listener and the MCP server already share: a second
# copy of these words in the listener is the drift that copy would become.
REACH_EXPOSED = (
    "WHAT YOU CAN SEE: only the entities Home Assistant exposes to voice "
    "assistants. The list above holds the ones you control, by room; "
    "sensors, doors, calendars, to-do lists and anything without a room are "
    "not on it, so look with get_all_states (domain and name_filter) before "
    "you say something is not exposed. An entity it does not return is "
    "off-limits to this agent by the owner's choice: say so in "
    "one sentence (it can be exposed under Settings → Voice assistants, or "
    "this agent's access raised in its brAIn settings) and do NOT try to "
    "reach it another way — not through its area, history, a script, a "
    "brAIn tool or a shell command.")
REACH_HOUSE = (
    "WHAT YOU CAN SEE: every entity in the house, exposed to Assist or not. "
    "Never tell the user an entity has to be exposed. The map above lists "
    "what is controllable by room; anything else, find with get_all_states "
    "(domain and name_filter) and use it directly.")
TOOLS_HA = (
    "WHAT YOU CAN DO: every Home Assistant tool you have — read states, "
    "history and statistics, call services, run scenes and scripts — plus "
    "brAIn's measurements (what is normal for a device, why something "
    "changed) and what it remembers. A Lovelace dashboard is changed with "
    "services, not files: read it with get_dashboard, then save it with "
    "call_service brain.update_dashboard (the old one is backed up, and "
    "brain.restore_dashboard puts it back). You have no shell and cannot "
    "edit files: for a change to automations or configuration YAML, say it "
    "needs the brAIn chat or an agent with full admin access.")
# The voice level: the same, less what voice is refused. It was told it
# could reach "open findings" and "activity", which every voice-level call
# then refused.
TOOLS_VOICE = (
    "WHAT YOU CAN DO: control what is exposed to you, now or once on a "
    "timer (timed_action), and read it, its history "
    "and statistics, the forecast, and what brAIn remembers. You have no "
    "shell and cannot edit files: for a change to automations or "
    "configuration, say it needs the brAIn chat.")
TOOLS_ADMIN = (
    "WHAT YOU CAN DO: this agent has FULL ADMIN access, the same as the "
    "brAIn chat — every Home Assistant tool and brAIn tool, plus shell "
    "commands (including the `brain` and `ha` CLIs), reading and editing "
    "files under /config (automations, scripts, YAML) and the web. Use them "
    "when the request needs them, without being asked how; say briefly what "
    "you changed. Never open or repeat what holds passwords and keys: "
    "secrets.yaml, /config/.storage, /data/options.json, /data/.brain_env. "
    "Spoken replies stay short.")


def capabilities(exposed_only: bool, mcp_only: bool) -> str:
    """The block an agent is told about its own reach, for its two switches."""
    tools = TOOLS_ADMIN if not mcp_only else (TOOLS_VOICE if exposed_only else TOOLS_HA)
    return ("\n\n" + (REACH_EXPOSED if exposed_only else REACH_HOUSE)
            + "\n" + tools)


def homekit_gaps(live: list[str], bridges: list[tuple], cap: int) -> dict:
    """What no HomeKit bridge carries, over all of them together.

    ``bridges`` is ``(what it carries, its filter's own exclude_entities,
    whether it is switched on)`` for each, None for what one whose settings
    did not answer carries. One that is off carries nothing. A house splits its things over several bridges, so
    what one leaves to another is not missing. An entity somebody excluded by
    name was left out on purpose, and is listed as that. While a bridge
    cannot be read nothing is called missing: it may be the one."""
    if not bridges:
        return {}
    bridges = [(c, named) for c, named, on in bridges if on]
    if not bridges:
        return {"homekit_off": "No HomeKit bridge is switched on, so nothing "
                               "reaches HomeKit.",
                "homekit_missing": sorted(live)[:cap],
                "homekit_missing_count": len(live)}
    carried = set().union(*(c or () for c, _named in bridges))
    named = set().union(*(n or () for _c, n in bridges))
    apart = sorted(e for e in live if e not in carried and e in named)
    out = {"homekit_left_out_on_purpose": apart[:cap],
           "homekit_left_out_on_purpose_count": len(apart)}
    if any(c is None for c, _named in bridges):
        return {**out, "homekit_missing_unknown": (
            "A HomeKit Bridge's settings could not be read, so what is "
            "missing from HomeKit is not known.")}
    missing = sorted(e for e in live if e not in carried and e not in named)
    return {**out, "homekit_missing": missing[:cap],
            "homekit_missing_count": len(missing)}


def main(argv: list[str]) -> int:
    """`refresh` writes the cache; `filter` filters a map on stdin."""
    verb = argv[1] if len(argv) > 1 else ""
    path = argv[2] if len(argv) > 2 else CACHE_FILE
    if verb == "refresh":
        try:
            snap = refresh(_default_ws(), path)
        except Exception as exc:  # noqa: BLE001
            print(f"exposure: could not read Home Assistant: {exc}", file=sys.stderr)
            return 1
        print(f"exposure: {len(snap['exposed'])} exposed, {len(snap['hidden'])} not")
        return 0
    if verb == "filter":
        snap = load(path, TTL_S)
        if snap is None:
            try:
                snap = refresh(_default_ws(), path)
            except Exception as exc:  # noqa: BLE001
                print(f"exposure: could not read Home Assistant: {exc}", file=sys.stderr)
                snap = None
        sys.stdout.write(filter_map(sys.stdin.read(), snap))
        return 0 if snap is not None else 1
    if verb == "capabilities":
        # `capabilities <exposed 0|1> <mcp_only 0|1>`, for the shell listener.
        flags = [a == "1" for a in argv[2:4]]
        if len(flags) != 2:
            print("usage: brain_exposed.py capabilities 0|1 0|1", file=sys.stderr)
            return 2
        sys.stdout.write(capabilities(*flags))
        return 0
    print("usage: brain_exposed.py refresh|filter|capabilities [cache-path]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))


# How long a HomeKit Bridge gets to come back from a reload, and how long the
# old one may still be answering when what was asked for never shows.
RELOAD_S = 40
SETTLED_S = 15


def also_changed(before, add, remove, read, *, within: float = RELOAD_S,
                 settled: float = SETTLED_S, every: float = 1) -> dict:
    """What a HomeKit Bridge gained and lost in a reload besides ``add`` and
    ``remove``. ``before`` is what it carried, ``read()`` what it carries now,
    None while it is not running. A reload reads every entity afresh, so
    whatever changed since the last one shows only then: an entity whose id
    was changed is no longer the one an exclude list names."""
    started = time.monotonic()
    now = None
    while before is not None and time.monotonic() - started < within:
        time.sleep(every)
        now = read()
        # Some of what is asked for never becomes an accessory, so waiting
        # for it ends; until then the bridge may be the one from before.
        if now is not None and ((set(add) <= now and not set(remove) & now)
                                or time.monotonic() - started >= settled):
            break
    if before is None or now is None:
        return {"also_changed": "not known",
                "warning": "What this bridge carries before and after its reload could not "
                           "be compared, so other accessories may have come or gone. "
                           "assistant_exposure says what it reaches now."}
    gained = sorted(now - before - set(add))
    lost = sorted(before - now - set(remove))
    out = {"also_gained": gained, "also_lost": lost}
    says = []
    if gained:
        says.append("The reload also made these reachable from HomeKit and Siri, which "
                    f"nobody asked for: {', '.join(gained)}. Tell the household, and exclude "
                    "any that was kept away on purpose.")
    if lost:
        says.append(f"The reload also took these away: {', '.join(lost)}.")
    if says:
        out["warning"] = " ".join(says)
    return out
