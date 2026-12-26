#!/usr/bin/env python3
"""
BRUH Minecraft ingress panel — aiohttp API + static asset server.

Routes
------
GET  /                      — dashboard HTML
GET  /style.css, /app.js, /software.js — static assets
GET  /api/status            — current stats + state
GET  /api/players           — player list (JSON)
GET  /api/backups           — list backups (git commits + tar archives)
GET  /api/properties        — current server.properties
POST /api/properties        — update a managed key
POST /api/command           — run arbitrary RCON command
POST /api/say               — broadcast chat message (uses /say)
POST /api/player/<name>/<op|deop|kick|ban|pardon|whitelist_add|whitelist_remove>
POST /api/backup            — trigger a backup now
POST /api/restore/<ref>     — restore git commit or tar archive by name
POST /api/restart           — stop the server; run.sh auto-restarts
POST /api/stop              — graceful stop (clears auto-restart flag file)
GET  /api/logs/tail         — Server-Sent Events stream of console.log tail
GET  /api/world             — what is going on in the world (mcworld snapshot)
GET  /api/world/journal     — the days journalled, or ?day=YYYY-MM-DD's events
GET  /api/builds            — the companion's build log, newest first (?status=)
POST /api/builds            — add a job;  GET/PATCH/DELETE /api/builds/<id>
POST /api/builds/<id>/render — draw the job's box from above into its picture
POST /api/world/rename      — rename the active world to a name as said ("Our World")
GET  /api/companion         — the companion's hands: who it is (as brAIn last said),
                              whether brAIn is installed, places, questions, the
                              action log, what it said, the account check
POST /api/companion/identity — {"name", "colour", "active", "by", "model"} from brAIn
POST /api/companion/say     — {"to", "message", "name", "colour", "chime", "by"}
POST /api/companion/appear  — {"player", "seconds", "kind", "name", "colour", "chime", "by"}
POST /api/companion/ask     — {"player", "question", "options", "person", "name", "by"}
POST /api/companion/build   — {"blocks", "player", "dimension", "title", "name", "by"}
POST /api/companion/look    — {"player" | "x","y","z", "size", "dimension"}: the blocks in a box
POST /api/companion/edit    — {"blocks", "fills", "shapes", "player", "dimension", "title",
                              "name", "by", "job"}: a trusted edit (anything, anywhere),
                              snapshotted for Undo
POST /api/companion/actions/<id>/undo — put back what one action changed (or "last")
POST /api/companion/jobs/<job>/undo   — put back every edit recorded for a job
POST /api/companion/progress — {"to", "text", "percent"}: a job's progress on the action bar
POST /api/companion/bar — {"player", "key", "text", "percent", "end"}: a job's boss bar
POST /api/companion/spyglass — {"player", "name"}: one named spyglass unless they have it
POST /api/companion/thought — {"player", "text", "state", "key", "title", "percent", "name"}:
                              one step of the companion's thinking (BRUH Sight's bubble)
POST /api/companion/journal — {"player", "name"}: the book that opens the stream of thought
POST /api/atlas             — {"player" | "x","z","y","dimension", "radius", "query"}:
                              buildings, rooms and roads near, where it is, a search
POST /api/atlas/room        — {"player" | "room" | "x","y","z", "dimension"}: one room in full
POST /api/atlas/labels      — {"room" | "building" | "x","y","z", "dimension", "name", "by"}
POST /api/companion/zones   — a named place; DELETE /api/companion/zones/<name>
GET  /api/companion/legacy  — the 1.17.7 engine's per-world state, for brAIn to keep;
                              POST /api/companion/legacy/retire once it has
GET  /api/changelog         — CHANGELOG.md, newest release first

Runs as the `minecraft` user on 0.0.0.0:8099. The HA supervisor proxies the
ingress URL into /api/hassio_ingress/<token>/...; we therefore use only
relative links in the HTML and let aiohttp serve at /.

Why 0.0.0.0 is not the same as "public"
---------------------------------------
This add-on sets `host_network: true` (Bedrock LAN discovery needs it), so
binding 0.0.0.0:8099 puts this server on the *host's* network — reachable
from every device on the LAN, with no Home Assistant login in front of it.
Ingress is a proxy, not a gate: it authenticates its own callers and has
no say over anyone who types the IP directly. Until the `_lan_gate`
middleware below, `POST /api/command` (arbitrary RCON), world delete and
restore all answered those callers. That is the exposure Home Assistant
documented in GHSA-gh5m-4m97-c95h.

The gate allows the Supervisor (ingress) and loopback everything, the other
apps on the Supervisor's network a read, and nobody else anything — except
the two paths that must stay public: `/pack/{name}`, which
Minecraft clients fetch the resource pack from, and `/api/health`, which
the Supervisor watchdog polls and which reports liveness only.
"""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import hashlib
import ipaddress
import json
import logging
import os
import re
import shutil
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

import aiofiles
from aiohttp import web

# The RCON client lives next to the other shell/python tools. Adding its
# directory to sys.path keeps the import working both in production (where
# run.sh copies scripts to /opt/bruh-mc/scripts) and in the unit-test
# harness, which exercises panel/server.py directly from the repo checkout.
_SCRIPTS_DIR = os.environ.get(
    "BRUH_MC_SCRIPTS_DIR",
    "/opt/bruh-mc/scripts",
)
for _candidate in (_SCRIPTS_DIR, str(Path(__file__).resolve().parent.parent / "scripts")):
    if _candidate and _candidate not in sys.path:
        sys.path.insert(0, _candidate)
from rcon_client import Rcon, save_and_stop  # noqa: E402
import console_reply  # noqa: E402
import memory_check  # noqa: E402
import skins  # noqa: E402
import world_extras  # noqa: E402

# panel/addons.py sits beside this file. It is loaded by path under its own
# name rather than by putting this directory on sys.path: every panel in the
# repository has a `server.py`, and a directory pushed to the front of the
# path makes the next `import server` anywhere in the same process answer
# with this one.
def _load_beside(name: str, filename: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().parent / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_addons():
    return _load_beside("bruh_mc_addons", "addons.py")


addons = _load_addons()
# The world-activity layer (who is on, where, the feed, the journal and
# the build log) and the top-down renderer of a build's box.
mcworld = _load_beside("bruh_mc_world", "mcworld.py")
mcmap = _load_beside("bruh_mc_map", "mcmap.py")
# What the add-on list has to ask for: packs the world has switched off,
# plugin data and what plugins complained about in the log.
addon_facts = _load_beside("bruh_mc_addon_facts", "addon_facts.py")
# The companion's hands in the world: a body, words, choice pads and an
# undoable action log, on top of the world's senses. Mechanics only — a
# companion (brAIn's) decides, through the integration's services.
companion = _load_beside("bruh_mc_companion", "companion.py")
# What is where in the whole world (buildings, rooms, roads, labels), indexed
# from the region files in the background; and the spyglass a player points
# with (the bruh_companion data pack, polled over RCON).
atlas_mod = _load_beside("bruh_mc_atlas", "atlas.py")
spyglass = _load_beside("bruh_mc_spyglass", "spyglass.py")
# The live world from the BRUH Sight plugin inside the server (Paper/Purpur):
# players, what they look at, and blocks as they are now. Without it the
# panel reads RCON and the saved world, as above.
sight_mod = _load_beside("bruh_mc_sight", "sight.py")
# Skript scripts and data pack functions written into the running world
# (the `write_script` / `remove_script` services).
worldscripts = _load_beside("bruh_mc_worldscripts", "worldscripts.py")
# What was asked for somebody who is not playing, kept until they join
# (`next_join` on set_gamemode, give, companion_say and set_skin).
nextjoin = _load_beside("bruh_mc_nextjoin", "nextjoin.py")
# Finished maps drawn from the region files and handed to a player
# (the `render_maps` service).
maps_mod = _load_beside("bruh_mc_maps", "maps.py")
# Which git snapshots the Backups tab lists (weeks of them, play stands out).
snapshots = _load_beside("bruh_mc_snapshots", "snapshots.py")

# ---------------------------------------------------------------------------
# Paths / constants
# ---------------------------------------------------------------------------
HERE = Path(__file__).resolve().parent
STATIC = HERE
MC_SERVER_DIR = Path(os.environ.get("MC_SERVER_DIR", "/config/minecraft"))
_MC_BACKUP_DIR_ENV = Path(os.environ.get("MC_BACKUP_DIR", "/config/minecraft-backups"))
MC_PANEL_STATE = Path(os.environ.get("MC_PANEL_STATE", "/data/panel"))
MC_BACKUPS_ROOT = Path(os.environ.get("MC_BACKUPS_ROOT", "/config/minecraft-backups"))
# Resource packs are GLOBAL (one pack serves multiple worlds), so they live
# alongside the worlds directory rather than inside any one of them.
MC_RESOURCE_PACKS = Path(os.environ.get("MC_RESOURCE_PACKS", "/config/resource-packs"))
MC_CONSOLE_LOG = Path(os.environ.get("MC_CONSOLE_LOG", str(MC_PANEL_STATE / "console.log")))
MC_INPUT_FIFO = Path(os.environ.get("MC_INPUT_FIFO", "/tmp/mc-stdin.fifo"))
SCRIPTS_DIR = Path("/opt/bruh-mc/scripts")
# Add-on version, exported by run.sh via resolve_addon_version. Used to
# cache-bust style.css + app.js so a HA add-on update is picked up by the
# browser without users having to hard-refresh. Falls back to "dev" if the
# var isn't set (test harness, local podman builds with broken templating).
ADDON_VERSION = os.environ.get("ADDON_VERSION", "dev")


def _resolve_backup_dir() -> Path:
    """Return the active world's backup directory.

    `MC_BACKUP_DIR` is normally exported by run.sh pointing directly at
    `/config/minecraft-backups/<active>/`. For belt-and-suspenders against
    older deployments where the env var still points at the parent dir
    (the legacy pre-1.5.6 layout), drop down into `<active>/` ourselves
    when the parent looks like a profile container — that's where git/
    and archives/ actually live.
    """
    base = _MC_BACKUP_DIR_ENV
    if (base / "git").is_dir() or (base / "archives").is_dir():
        return base
    active = os.environ.get("ACTIVE_WORLD", "").strip()
    if active and (base / active).is_dir():
        return base / active
    # No usable subdir — return as-is. Callers handle the missing case.
    return base


MC_BACKUP_DIR = _resolve_backup_dir()

RCON_HOST = "127.0.0.1"
RCON_PORT = 25575
BIND_HOST = "0.0.0.0"
BIND_PORT = 8099

log = logging.getLogger("bruh_minecraft.panel")


# ---------------------------------------------------------------------------
# LAN gate — who is allowed to reach the management API
# ---------------------------------------------------------------------------
# Ingress requests arrive from the Supervisor's own address, which is the one
# Home Assistant tells an ingress app to accept, and the add-on calls itself
# over loopback. Those two may do anything.
_TRUSTED_NETWORKS = tuple(
    ipaddress.ip_network(cidr) for cidr in (
        "172.30.32.2/32",          # the Supervisor: ingress, the watchdog
        "127.0.0.0/8",
        "::1/128",
    )
)
# The rest of the hassio bridge is every other app in the house, none of which
# signed in. They may read the panel (brAIn photographs it) and change nothing.
_READER_NETWORKS = tuple(
    ipaddress.ip_network(cidr) for cidr in (
        "172.30.32.0/23",
        "fd0c:ac1e:2100::/48",
    )
)

# Paths that answer anyone. Both are reads, and neither exposes state:
# a resource pack is by definition handed to every player who joins, and
# health is a liveness bit for the Supervisor watchdog.
_PUBLIC_PREFIXES = ("/pack/", "/api/health")


def _peer_ip(request: web.Request) -> str | None:
    """Source address of the connection itself.

    Deliberately NOT X-Forwarded-For: that header is set by the client on a
    direct connection, so trusting it would let a LAN caller claim to be the
    Supervisor and walk straight through this gate.
    """
    peer = request.transport.get_extra_info("peername") if request.transport else None
    # A TCP peername is (host, port[, ...]); a unix-socket one is a string
    # path, and a closed transport gives None. Only the tuple form carries
    # an address — anything else has no address to trust, and `_is_trusted`
    # turns that into a refusal rather than an exception in the middleware.
    if not isinstance(peer, tuple) or not peer:
        return None
    host = peer[0]
    if not isinstance(host, str):
        return None
    # IPv4-mapped IPv6 (::ffff:192.168.1.5) — compare as the IPv4 it is.
    if host.startswith("::ffff:"):
        host = host[len("::ffff:"):]
    return host


def _in(host: str | None, networks) -> bool:
    if not host:
        return False
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def _is_trusted(host: str | None) -> bool:
    return _in(host, _TRUSTED_NETWORKS)


def _may_read(request: web.Request, host: str | None) -> bool:
    return request.method in ("GET", "HEAD") and _in(host, _READER_NETWORKS)


@web.middleware
async def _lan_gate(request: web.Request, handler):
    """Refuse management requests that did not come through the Supervisor."""
    if any(request.path.startswith(p) for p in _PUBLIC_PREFIXES):
        return await handler(request)

    host = _peer_ip(request)
    if _is_trusted(host) or _may_read(request, host):
        return await handler(request)

    # The refused request's own path goes into this line, and aiohttp hands
    # it to us percent-decoded — so `%0a` in a URL arrives as a real newline
    # and a caller could otherwise write whatever it liked into the log as a
    # line of its own. Everything the caller chose is flattened to one line
    # and capped before it is formatted in.
    log.warning(
        "refused %s %s from %s — the panel is reachable on the LAN because "
        "host_network is on, but only Home Assistant may drive it",
        _for_log(request.method), _for_log(request.path), _for_log(host or "unknown"),
    )
    return web.json_response(
        {"error": "forbidden: open this panel from Home Assistant"},
        status=403,
    )


# ---------------------------------------------------------------------------
# Console-stream noise filter
# ---------------------------------------------------------------------------
# stats-collector.py polls Paper over RCON every 15 seconds for /list and
# (when supported) /tps and /version. Each RCON round-trip emits THREE log
# lines into console.log:
#
#   [hh:mm:ss INFO]: Thread RCON Client /127.0.0.1 started
#   [hh:mm:ss INFO]: [Essentials] Rcon issued server command: /list
#   [hh:mm:ss INFO]: Thread RCON Client /127.0.0.1 shutting down
#
# So every minute the live console picks up 12 noise lines, drowning out
# the actual server events users care about (joins, deaths, chat, plugin
# warnings). Backup runs add three more lines per snapshot via save-off /
# save-all flush / save-on. We strip these at the SSE boundary so the
# console.log file on disk stays complete for offline debugging while
# the live view stays useful. (See CHANGELOG 1.5.6 for the full story.)
_RCON_NOISE_PATTERNS = (
    re.compile(r"Thread RCON Client /127\.0\.0\.1 (started|shutting down)"),
    re.compile(
        r"\[Essentials\] Rcon issued server command: "
        r"/(list|tps|version|save-all|save-off|save-on)\b"
    ),
)


def _is_rcon_noise(line: str) -> bool:
    return any(p.search(line) for p in _RCON_NOISE_PATTERNS)


def _for_log(value: str, limit: int = 256) -> str:
    """Flatten caller-supplied text to a single bounded log line.

    Spelled out as `replace` calls rather than one `re.sub` because the
    line break is the whole point: a `\\r` or `\\n` reaching the log is
    what lets a caller write log lines of its own, and each one is worth
    seeing named here.
    """
    return (str(value)
            .replace("\r\n", " ").replace("\n", " ")
            .replace("\r", " ").replace("\t", " ")[:limit])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _under(base: Path, *parts: str) -> Path:
    """Join `parts` under `base` and prove the result stayed there.

    Every caller validates its name first — `VALID_WORLD_NAME`,
    `VALID_PACK_NAME`, or an inline `re.fullmatch` — and none of those
    patterns can produce a separator, so this second lock never fires in
    practice. It is here because this panel runs with `host_network:
    true` and hands out world delete, restore and upload: containment
    should be a property of the path being used, visible where the path
    is built, rather than of a pattern defined four hundred lines away.
    """
    root = base.resolve()
    path = (root / Path(*parts)).resolve()
    if path != root and root not in path.parents:
        raise web.HTTPBadRequest(text="bad path")
    return path


def _rcon_password() -> str:
    secret = MC_PANEL_STATE / "rcon.secret"
    if secret.is_file():
        return secret.read_text().strip()
    return os.environ.get("RCON_PASSWORD", "")


def _read_json(path: Path, default: dict | list) -> dict | list:
    try:
        return json.loads(path.read_text())
    except Exception:  # noqa: BLE001
        return default


def _rcon_sync(command: str) -> str:
    # A save answers when every loaded chunk is on disk, long after the few
    # seconds anything else takes.
    wait = SAVE_WAIT_S if command.startswith("save-all") else 5
    with Rcon(RCON_HOST, _rcon_password(), port=RCON_PORT, timeout=wait) as r:
        return r.command(command)


async def _rcon_command(command: str) -> str:
    return await asyncio.to_thread(_rcon_sync, command)


async def _rcon_answer(command: str, **listen) -> str:
    """A command typed by a person or a service: what was said to it through
    BRUH Sight (late answers included), else RCON's reply, or — when a
    plugin answered the console instead of the sender — the console lines it
    wrote (scripts/console_reply.py)."""
    return await asyncio.to_thread(
        console_reply.command, _rcon_sync, command, MC_CONSOLE_LOG,
        server_dir=MC_SERVER_DIR, **listen)


def _unescape_java_property(value: str) -> str:
    """Reverse the escaping Java's `Properties.store()` applies to values.

    Minecraft re-saves `server.properties` on shutdown using Java's
    Properties format, which escapes `:`, `=`, `#`, `!`, leading whitespace,
    and `\\` itself. The on-disk file ends up with values like
    `level-type=minecraft\\:normal` and the panel was displaying the raw
    escaped form (the literal backslash), which was confusing.

    We unescape conservatively: only the handful of escapes Java's properties
    writer emits. Unicode `\\uXXXX` is handled because Minecraft's MOTD can
    contain it. Anything else `\\?` falls through unchanged so we never
    corrupt a value we didn't recognise."""
    if "\\" not in value:
        return value
    out: list[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch != "\\" or i + 1 >= len(value):
            out.append(ch)
            i += 1
            continue
        nxt = value[i + 1]
        if nxt in ":=# !\\":
            out.append(nxt); i += 2
        elif nxt == "n":  out.append("\n"); i += 2
        elif nxt == "t":  out.append("\t"); i += 2
        elif nxt == "r":  out.append("\r"); i += 2
        elif nxt == "u" and i + 5 < len(value):
            try:
                out.append(chr(int(value[i + 2:i + 6], 16))); i += 6
            except ValueError:
                out.append(ch); i += 1
        else:
            out.append(ch); i += 1
    return "".join(out)


def _property_line(key: str, value: str) -> str:
    """One line of server.properties, with what `_unescape_java_property`
    undoes put back: a line break written as it is ends the value there and
    makes a key of the rest."""
    value = (value.replace("\\", "\\\\").replace("\n", "\\n")
             .replace("\r", "\\r").replace("\t", "\\t"))
    return f"{key}=" + ("\\" + value if value.startswith(" ") else value)


def _read_properties() -> dict[str, str]:
    props: dict[str, str] = {}
    path = MC_SERVER_DIR / "server.properties"
    if not path.is_file():
        return props
    for line in path.read_text().splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        # Java's Properties.store() escapes colons/equals/etc. in values; we
        # unescape so the panel shows readable values (e.g. `minecraft:normal`
        # instead of `minecraft\:normal`).
        props[key.strip()] = _unescape_java_property(value)
    return props


# Per-world gameplay keys the panel may edit, with their value type. As of
# 1.8.0 these live ONLY in the active world's server.properties (there are no
# global add-on options for them anymore), so editing here writes straight to
# that file — which IS the source of truth, so the change persists and is
# per-world. `type` drives validation. enforce-whitelist is deliberately
# absent: it has no independent meaning (the add-on derives it from
# white-list), so it shows up read-only. So is level-name: it is the folder the
# server loads, so another name here opens a new, empty world and leaves the
# old one out of the next backup. A world is renamed on the Worlds tab, which
# moves its folders with it.
EDITABLE_PROP_TYPES: dict[str, str] = {
    "motd": "str",
    "difficulty": "enum",
    "gamemode": "enum",
    "force-gamemode": "bool",
    "max-players": "int",
    "view-distance": "int",
    "simulation-distance": "int",
    "pvp": "bool",
    "allow-flight": "bool",
    "white-list": "bool",
    "spawn-protection": "int",
    "enable-command-block": "bool",
    "op-permission-level": "int",
    "online-mode": "bool",
    "enforce-secure-profile": "bool",
    "hardcore": "bool",
    "allow-nether": "bool",
    "generate-structures": "bool",
    "spawn-monsters": "bool",
    "spawn-animals": "bool",
    "spawn-npcs": "bool",
    "prevent-proxy-connections": "bool",
    "hide-online-players": "bool",
    "resource-pack": "str",
    "resource-pack-sha1": "str",
    "require-resource-pack": "bool",
    "max-world-size": "int",
    "network-compression-threshold": "int",
    "entity-broadcast-range-percentage": "int",
    "level-seed": "str",
    "level-type": "enum",
    "initial-enabled-packs": "str",
    "initial-disabled-packs": "str",
    "connection-throttle": "int",
    "player-idle-timeout": "int",
}

EDITABLE_PROPS = set(EDITABLE_PROP_TYPES)


# Allowed values for the enum properties (mirrors config.yaml's old schema).
# Validating BEFORE we touch RCON or write the file (a) gives the user a clear
# error and (b) stops a value with spaces (e.g. "creative SomeProbe") from
# smuggling extra arguments into the `gamemode <v> @a` RCON command.
_PROP_ENUMS = {
    "difficulty": {"peaceful", "easy", "normal", "hard"},
    "gamemode": {"survival", "creative", "adventure", "spectator"},
    "level-type": {
        "minecraft:normal", "minecraft:flat", "minecraft:large_biomes",
        "minecraft:amplified", "minecraft:single_biome_surface",
        # Allow legacy short forms too.
        "default", "flat", "largebiomes", "amplified",
    },
}
# Int ranges for editable int properties.
_PROP_INT_RANGE = {
    "max-players": (1, 1000),
    "view-distance": (3, 32),
    "simulation-distance": (3, 32),
    "spawn-protection": (0, 10000),
    "max-world-size": (1, 29999984),
    "network-compression-threshold": (-1, 65536),
    "entity-broadcast-range-percentage": (10, 1000),
    "op-permission-level": (1, 4),
    "connection-throttle": (0, 60000),
    "player-idle-timeout": (0, 1440),
}


def _validate_prop_value(key: str, value: str, type_: str) -> str | None:
    """Return None if `value` is acceptable for `key`, else an error string.

    Rejects anything that would corrupt server.properties (newlines),
    out-of-range ints, bad enums, or non-bool bools — which also closes
    RCON argument-smuggling on the live-applied keys."""
    if "\n" in value or "\r" in value:
        return "value may not contain line breaks"
    if type_ == "bool":
        if value.strip().lower() not in ("true", "false"):
            return f"{key} must be true or false"
        return None
    if type_ == "int":
        try:
            n = int(value.strip())
        except ValueError:
            return f"{key} must be a whole number"
        lo, hi = _PROP_INT_RANGE.get(key, (None, None))
        if lo is not None and (n < lo or n > hi):
            return f"{key} must be between {lo} and {hi}"
        return None
    if type_ == "enum":
        allowed = _PROP_ENUMS.get(key)
        if allowed is not None and value not in allowed:
            return f"{key} must be one of: {', '.join(sorted(allowed))}"
    return None

# ---------------------------------------------------------------------------
# Hardware-aware settings recommender
# ---------------------------------------------------------------------------
# Proposes values for the keys that actually move performance: memory_mb
# (global add-on option), view-distance + simulation-distance (per-world
# server.properties). The memory figure is scripts/memory_check.py's, the one
# the Dashboard's warning names, and it follows what else runs on the host now.
def _recommend_settings() -> dict:
    """Return a dict of recommended values + rationale for the panel UI."""
    mem, srv = memory_check.look(MC_PANEL_STATE)
    cpu_count = os.cpu_count() or 2
    memory_mb = memory_check.suggested_mb(mem, srv)

    # View / sim distance scale with the heap we recommended. simulation
    # distance is the bigger TPS lever, so keep it ≤ view-distance.
    if memory_mb >= 6144:
        view_distance, simulation_distance = 12, 10
    elif memory_mb >= 3072:
        view_distance, simulation_distance = 10, 8
    elif memory_mb >= 2048:
        view_distance, simulation_distance = 8, 6
    else:
        view_distance, simulation_distance = 6, 5

    return {
        "host_total_mb": mem.get("total", 0),
        "room_mb": max(0, memory_check.room_mb(mem, srv)) if mem else 0,
        "cpu_count": cpu_count,
        "memory_mb": memory_mb,
        "view_distance": view_distance,
        "simulation_distance": simulation_distance,
        "rationale": {
            "memory": memory_check.why(mem, srv),
            "distances": (
                f"Picked to keep memory pressure low at {memory_check.gb(memory_mb)}. "
                f"simulation-distance is the bigger TPS lever so it's kept "
                f"≤ view-distance."
            ),
            "cpus": f"Detected {cpu_count} CPU(s); Aikar's flags handle the rest.",
        },
    }


# Player-name validator for the Players tab actions (op/kick/ban/whitelist).
# Vanilla Mojang names are `[A-Za-z0-9_]{1,16}`, but with Geyser + Floodgate
# enabled (the default on this add-on) Bedrock players join with a
# Floodgate username-prefix — `.` by default, configurable to `*` or any
# single ASCII char. The prefix counts toward the 16-char Minecraft limit.
# Without this, OP/kick/ban from the Players tab returns "invalid name" for
# every Bedrock player (the leading dot is rejected) and the user has to
# fall back to the console. We accept `.`, `*`, and `_` anywhere; the
# character set is still tightly bounded so no quoting/injection risk
# downstream over RCON.
VALID_PLAYER_NAME = re.compile(r"^[A-Za-z0-9_.*]{1,16}$")


# ---------------------------------------------------------------------------
# Routes: static
# ---------------------------------------------------------------------------
def _render_index_html() -> str:
    """Return index.html with `__VERSION__` placeholders substituted for
    the running add-on version. Used as a cheap cache-buster — every
    release ships a new `?v=<version>` query string on style.css / app.js
    links so the browser never sticks on a stale stylesheet from the
    previous add-on version. (1.5.7's nav fix landed but users kept
    seeing the broken 1.5.6 layout because their browsers cached the
    old style.css — that's the bug this works around.) Read fresh per
    request rather than at module load because tests rewrite index.html
    in place; the cost is one ~12 KB file read, which is negligible
    against the rest of the request pipeline.
    """
    html = (STATIC / "index.html").read_text()
    return html.replace("__VERSION__", ADDON_VERSION)


async def index(_: web.Request) -> web.Response:
    return web.Response(
        text=_render_index_html(),
        content_type="text/html",
        # Don't let the HTML itself get cached — without this the browser
        # would happily reuse a cached index.html with last release's
        # version string baked in, defeating the cache-busting query.
        headers={"Cache-Control": "no-store"},
    )


async def favicon(_: web.Request) -> web.Response:
    icon = STATIC / "favicon.svg"
    if icon.is_file():
        return web.FileResponse(icon)
    return web.Response(status=404)


# ---------------------------------------------------------------------------
# Routes: API — status / info
# ---------------------------------------------------------------------------
async def api_status(_: web.Request) -> web.Response:
    stats = _read_json(MC_PANEL_STATE / "stats.json", {})
    state = _read_json(MC_PANEL_STATE / "state.json", {})
    meta = _read_json(MC_SERVER_DIR / ".server-meta.json", {})
    launcher_pid = (MC_PANEL_STATE / "launcher.pid")
    running = launcher_pid.is_file()
    if running:
        try:
            pid = int(launcher_pid.read_text().strip())
            os.kill(pid, 0)
        except Exception:  # noqa: BLE001
            running = False
    memory, held = None, 0
    if running:
        memory = await asyncio.to_thread(_server_memory)
        held = await asyncio.to_thread(memory_check.resident_mb, MC_PANEL_STATE)
    return web.json_response({
        "running": running,
        "memory": memory,
        "memory_held_mb": held or None,
        "state": state,
        "stats": stats,
        "server_meta": meta,
        "setup_required": _setup_required(),
        "crash": _detect_crash(state),
        "memory_warning": (_read_json(MC_PANEL_STATE / "memory-warning.json", {}) or None),
    })


def _server_memory() -> dict | None:
    """The server's heap in use and its ceiling, in MB, as BRUH Sight reads
    them from the running JVM; None without the plugin (vanilla, Fabric,
    Forge, or Sight not answering), when the panel says only what is held and
    what is allocated. Sight's state is cached for a few seconds, so this adds no
    call per poll."""
    st = _sight().state()
    mem = st.get("memory") if isinstance(st, dict) else None
    if not isinstance(mem, dict):
        return None
    used, top = mem.get("used_mb"), mem.get("max_mb")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in (used, top)):
        return None
    return {"used_mb": int(used), "max_mb": int(top)}


# Marker file that records "the first-run wizard has been completed on this
# install." Lives under /data/ so it survives add-on upgrades (which preserve
# /data) and is cleared on uninstall (which clears /data) — exactly the
# lifecycle we want for the wizard.
SETUP_MARKER = MC_PANEL_STATE / ".setup-completed"


def _setup_required() -> bool:
    """True when the welcome wizard should be shown — i.e. this looks like a
    brand-new install.

    Gated on TWO signals so a single dropped/edited value can't make the
    wizard reappear after the user has already done it:

      1. The completed-marker file is missing (`/data/panel/.setup-completed`).
         Written on every successful wizard submit AND opportunistically by
         the panel whenever it sees a server that's actually been set up
         (EULA accepted *and* a world exists on disk) — that's the "upgrade
         from a pre-wizard release" case where the user shouldn't suddenly
         see the wizard.
      2. The EULA hasn't been accepted (`/data/options.json`'s `eula`
         field). This is also the gate run.sh checks before launching the
         JVM, so it lines up with "the server actually can't run yet."

    Both must be true for the wizard to show. After the user clicks Start
    the marker is written and we never bother them again, even if eula gets
    flipped back to false for some weird reason."""
    # Belt-and-suspenders: marker present always wins.
    if SETUP_MARKER.is_file():
        return False
    try:
        with open(os.environ.get("MC_OPTIONS_FILE", "/data/options.json")) as f:
            eula_accepted = bool(json.load(f).get("eula", False))
    except (OSError, ValueError):
        # Couldn't read options — err on the side of NOT showing the wizard.
        # If the user really does need setup, they can re-install or hit the
        # EULA gate in run.sh which logs a clear warning.
        return False
    # If EULA is accepted but the marker is missing (upgrade from a
    # pre-wizard release, or a panel-only restart), claim the setup-
    # completed state now so we never show the wizard for an already-
    # configured install.
    if eula_accepted:
        try:
            SETUP_MARKER.parent.mkdir(parents=True, exist_ok=True)
            SETUP_MARKER.write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        except OSError:
            # The marker only stops the wizard being shown again. Failing to write
            # it costs a wizard, not a configuration.
            pass
        return False
    # EULA is false AND no marker — true first run.
    return True


def _detect_crash(state: dict) -> dict | None:
    """Surface the last few lines of the console log when the server is in a
    'crashed' state — i.e. it was running, then exited non-zero, and the
    auto-restart loop has either kicked off a new attempt or given up. The
    panel uses this to render a banner with the actionable error.

    We treat `state.status == "stopped"` plus a recent non-zero exit as a
    crash. Run.sh writes `state.json` with `status: stopped` after every JVM
    exit, but only an UNEXPECTED stop deserves the crash banner — clicking
    the panel's Stop button writes `no_restart` first, which we honour by
    suppressing the banner.
    """
    if state.get("status") != "stopped":
        return None
    if (MC_PANEL_STATE / "no_restart").is_file():
        return None
    log_path = MC_CONSOLE_LOG
    if not log_path.is_file():
        return None
    # Show the last ~30 lines that look like error context.
    try:
        with open(log_path, errors="replace") as f:
            tail = f.readlines()[-200:]
    except OSError:
        return None
    if not tail:
        return None
    # Keep lines that look interesting (ERROR/WARN/Exception/stack frames).
    interesting = [
        ln.rstrip("\n") for ln in tail
        if re.search(r"\b(ERROR|SEVERE|Exception|Caused by|\tat )\b", ln)
    ]
    excerpt = (interesting or [ln.rstrip("\n") for ln in tail])[-30:]
    return {"excerpt": excerpt, "log_size": log_path.stat().st_size}


_JOINED_RE = re.compile(r"INFO\]: ([A-Za-z0-9_.*]{1,16}) joined the game$", re.M)


def _joined_in_log(tail: int = 400_000) -> set[str]:
    """Names the console log shows joining (a Bedrock player comes in through
    Floodgate and may not be in usercache.json)."""
    try:
        with open(MC_CONSOLE_LOG, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return set()
    return set(_JOINED_RE.findall(text))


def _played_uuids() -> set[str] | None:
    """The UUIDs that have player data in any world here (`playerdata/`,
    or `players/data/` from 26.1): the people who have actually been in a
    world. None when no world has the folder yet (nothing to go by)."""
    found: set[str] | None = None
    for pattern in ("*/playerdata/*.dat", "*/players/data/*.dat"):
        for path in MC_SERVER_DIR.glob(pattern):
            found = found if found is not None else set()
            found.add(path.stem.lower())
    return found


def _last_saved() -> dict[str, float]:
    """When each player's data was last written, by UUID: the server saves
    it as they leave (and while they play), so for someone offline it is when
    they were last on. Newest across the worlds here."""
    out: dict[str, float] = {}
    for pattern in ("*/playerdata/*.dat", "*/players/data/*.dat"):
        for path in MC_SERVER_DIR.glob(pattern):
            try:
                t = path.stat().st_mtime
            except OSError:
                continue
            key = path.stem.lower()
            out[key] = max(out.get(key, 0.0), t)
    return out


def _known_players(online: list) -> list[dict]:
    """Everyone the server's own files know: who has played here, is
    whitelisted or an operator, or is banned, each with their current roles.

    usercache.json is not a list of players: the server also writes to it
    every name a command looked up (`op list`, `whitelist add list`), so
    the word "list" became a row (#1180). A name there counts when its UUID
    has player data in a world, or the console log shows it joining (a
    Bedrock player through Floodgate). A name the poller read from the
    server's `/list` reply or a status ping is "online" only when it is
    known this way too."""
    def entries(fname: str) -> list[dict]:
        data = _read_json(MC_SERVER_DIR / fname, [])
        return [e for e in data if isinstance(e, dict) and isinstance(e.get("name"), str)] \
            if isinstance(data, list) else []

    def names(fname: str) -> list[str]:
        return [str(e["name"]) for e in entries(fname)]

    ops, white, banned = set(names("ops.json")), set(names("whitelist.json")), \
        set(names("banned-players.json"))
    played = _played_uuids()
    seen = {str(e["name"]) for e in entries("usercache.json")
            if played is None or str(e.get("uuid") or "").lower() in played} | _joined_in_log()
    on_file = seen | ops | white | banned
    online_set = {str(n) for n in online} & on_file
    # Last on: by the UUID the server's own name cache gives; a name it has
    # no UUID or player data for has no time (None, not a guess).
    saved = _last_saved()
    uuid_of = {str(e["name"]): str(e.get("uuid") or "").lower() for e in entries("usercache.json")}
    out = [{
        "name": n, "op": n in ops, "whitelisted": n in white,
        "banned": n in banned, "online": n in online_set,
        "last_seen": int(saved[uuid_of[n]]) if uuid_of.get(n) in saved else None,
    } for n in on_file if VALID_PLAYER_NAME.match(n)]
    out.sort(key=lambda p: (not p["online"], p["name"].lower()))
    return out


async def api_players(_: web.Request) -> web.Response:
    data = _read_json(MC_PANEL_STATE / "players.json", {
        "players": [], "online": 0, "max": 0,
    })
    if isinstance(data, dict):
        data["known"] = await asyncio.to_thread(_known_players, data.get("players") or [])
        # With the whitelist on, a name on no list cannot join; the row says so.
        data["whitelist_on"] = _read_properties().get("white-list", "").lower() == "true"
        data["waiting"] = _next_join().list()
    return web.json_response(data)


# Keys whose value is BAKED INTO the world at generation time — changing
# them post-creation has no effect on the existing save. The panel surfaces
# this clearly so users don't think "I changed level-seed but the world
# didn't change." (The world would need to be re-generated for these to
# matter; create a new world from the Worlds tab instead.)
WORLD_GEN_ONLY_KEYS = frozenset({
    "level-seed", "level-type",
    "initial-enabled-packs", "initial-disabled-packs",
})


# Keys the panel applies to the running server at once over RCON (see
# api_properties_post); every other editable key waits for a restart.
LIVE_PROPS = frozenset({"difficulty", "gamemode", "white-list"})

# What each key is called on the Properties tab; the key itself is shown
# small under it. A key not named here is shown as its words ("server-port"
# reads "Server port").
PROP_LABELS: dict[str, str] = {
    "motd": "Server list message",
    "gamemode": "Game mode",
    "force-gamemode": "Force game mode on join",
    "difficulty": "Difficulty",
    "max-players": "Maximum players",
    "pvp": "Players can hurt each other",
    "hardcore": "Hardcore",
    "online-mode": "Check Minecraft accounts",
    "white-list": "Whitelist only",
    "view-distance": "View distance (chunks)",
    "simulation-distance": "Simulation distance (chunks)",
    "level-type": "World type",
    "level-seed": "World seed",
    "allow-flight": "Allow flying",
    "spawn-protection": "Spawn protection radius",
    "enable-command-block": "Command blocks",
    "op-permission-level": "Operator permission level",
    "enforce-secure-profile": "Require signed chat",
    "allow-nether": "Allow the Nether",
    "generate-structures": "Generate structures",
    "spawn-monsters": "Monsters",
    "spawn-animals": "Animals",
    "spawn-npcs": "Villagers",
    "prevent-proxy-connections": "Block proxy connections",
    "hide-online-players": "Hide who is online",
    "resource-pack": "Resource pack link",
    "resource-pack-sha1": "Resource pack checksum",
    "require-resource-pack": "Require the resource pack",
    "max-world-size": "Maximum world size",
    "network-compression-threshold": "Network compression threshold",
    "entity-broadcast-range-percentage": "Entity view range (%)",
    "initial-enabled-packs": "Data packs on at creation",
    "initial-disabled-packs": "Data packs off at creation",
    "connection-throttle": "Connection throttle (ms)",
    "player-idle-timeout": "Idle kick (minutes)",
}


async def api_properties_get(_: web.Request) -> web.Response:
    props = _read_properties()
    # A line break shows as the `\n` that is typed for one: a text field drops
    # it. Saving takes the escapes back out, so a backslash is shown as two.
    # The world's name is said above the list, with where to change it.
    safe = {k: v.replace("\\", "\\\\").replace("\n", "\\n") for k, v in props.items()
            if k not in ("rcon.password", "management-server-secret", "level-name")}
    # Expose the type metadata so the panel can render typed widgets — a
    # `<select>` for `gamemode` / `difficulty` / `level-type`, a number
    # input for view-distance, a checkbox-like select for bools — instead
    # of plain text fields where the user has to guess what shape a value
    # takes (the "what goes in minecraft\:normal" confusion).
    return web.json_response({
        "properties": safe,
        "editable": sorted(EDITABLE_PROPS),
        "types": EDITABLE_PROP_TYPES,
        "enums": {k: sorted(v) for k, v in _PROP_ENUMS.items()},
        "int_ranges": {k: list(v) for k, v in _PROP_INT_RANGE.items()},
        # Per-key flags so the panel can render warnings without hardcoding
        # the same list in JS. Right now: world-gen-only keys that won't
        # affect an existing world if edited.
        "world_gen_only": sorted(WORLD_GEN_ONLY_KEYS),
        # When an edit takes effect, per key: at once (RCON), or on restart.
        "live": sorted(LIVE_PROPS),
        "labels": PROP_LABELS,
    })


async def api_properties_post(request: web.Request) -> web.Response:
    body = await request.json()
    key = str(body.get("key", "")).strip()
    value = str(body.get("value", "")).strip()
    if key not in EDITABLE_PROPS:
        return web.json_response({"error": f"key '{key}' not editable"}, status=400)

    # Validate before writing: rejects newline-injection into
    # server.properties, out-of-range ints / bad enums, and value-with-spaces
    # RCON argument smuggling on the live-applied keys.
    err = _validate_prop_value(key, value, EDITABLE_PROP_TYPES[key])
    if err:
        return web.json_response({"error": err}, status=400)

    # Write straight to the ACTIVE world's server.properties. That file is the
    # per-world source of truth — the add-on no longer overwrites gameplay keys
    # on boot — so this edit persists and stays scoped to this world.
    # A typed `\n` or `\u00a7` means what it means in the file itself.
    props = _read_properties()
    props[key] = _unescape_java_property(value)
    # The "creative doesn't stick" trap: Minecraft only applies `gamemode` to
    # NEW players; returning players keep their saved mode unless
    # `force-gamemode=true` is set. Older worlds (created before 1.7.0) often
    # have force-gamemode missing / false, so editing gamemode in the panel
    # would change the file but rejoining players would still land in their
    # previous mode. We auto-set force-gamemode=true alongside gamemode so
    # the user's intent ("set creative → everyone is creative") just works.
    # Power users who specifically want returning players to keep their mode
    # can flip force-gamemode back to false from the same Server Properties
    # tab — it's an editable key.
    auto_set_force_gamemode = False
    if key == "gamemode" and props.get("force-gamemode") != "true":
        props["force-gamemode"] = "true"
        auto_set_force_gamemode = True

    live_reply = None
    # Whether the running server took the change now, which is what the
    # row's Save says ("Saved ✓" or "Saved — restart to apply").
    applied = False
    if key == "white-list":
        # Before the file is written, unlike the others below: the server
        # answers this one by writing the properties it started with over the
        # file, and with them every change that waits for a restart.
        try:
            live_reply = await _rcon_command(f"whitelist {'on' if value == 'true' else 'off'}")
            applied = True
        except Exception as exc:  # noqa: BLE001
            live_reply = f"live-apply failed: {exc}"

    lines = [
        "# server.properties — active world is the source of truth.",
        "# Gameplay keys are edited here / from the panel and preserved on boot.",
        f"# Last edited via panel: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
    ]
    lines.extend(_property_line(k, props[k]) for k in sorted(props))
    tmp = MC_SERVER_DIR / "server.properties.tmp"
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(MC_SERVER_DIR / "server.properties")

    # Live-apply a handful of keys via RCON where possible (others need a
    # restart, which the frontend tells the user).
    try:
        if key == "difficulty":
            live_reply = await _rcon_command(f"difficulty {value}")
        elif key == "gamemode":
            # Set the default for new players AND move every online player —
            # `defaultgamemode` alone never touches players who have already
            # joined, which is the whole reason creative "didn't stick".
            await _rcon_command(f"defaultgamemode {value}")
            live_reply = await _rcon_command(f"minecraft:gamemode {value} @a")
        applied = applied or (key in LIVE_PROPS and key != "white-list")
    except Exception as exc:  # noqa: BLE001
        live_reply = f"live-apply failed: {exc}"

    if auto_set_force_gamemode:
        note = (
            "Also set force-gamemode=true so this mode sticks for returning "
            "players. Flip it back on the Properties tab if you want players "
            "to keep their own mode."
        )
        live_reply = note if not live_reply else f"{live_reply}\n{note}"

    return web.json_response({"ok": True, "live": live_reply, "applied": applied})


# ---------------------------------------------------------------------------
# Routes: API — settings recommender ("Tune for my hardware")
# ---------------------------------------------------------------------------
async def api_recommend_get(_: web.Request) -> web.Response:
    """Return the recommendation alongside the current effective values and a
    per-key delta, so the Tune dialog can show only what would actually
    change (or say "no changes needed" when settings already match)."""
    rec = _recommend_settings()
    # Current global memory_mb. /data/options.json only contains keys the
    # user has explicitly overridden — HA Supervisor stores defaults in the
    # schema, not the file. So a user who left memory_mb at the default 2048
    # gets nothing here, and we'd previously report "unset" in the Tune
    # dialog even though the server is happily running on 2048. Fall back
    # to the schema default when the key is absent.
    DEFAULT_MEMORY_MB = 2048
    cur_mem = DEFAULT_MEMORY_MB
    try:
        with open(os.environ.get("MC_OPTIONS_FILE", "/data/options.json")) as f:
            raw = json.load(f).get("memory_mb")
        if raw is not None:
            cur_mem = int(raw)
    except (OSError, ValueError, TypeError):
        pass  # keep the schema default
    # View / sim distance are per-world server.properties keys (the active
    # world is what's loaded via the symlink).
    props = _read_properties()
    def _as_int(s):
        try: return int(s)
        except (TypeError, ValueError): return None
    cur_view = _as_int(props.get("view-distance"))
    cur_sim = _as_int(props.get("simulation-distance"))

    rec["current"] = {
        "memory_mb": cur_mem,
        "view_distance": cur_view,
        "simulation_distance": cur_sim,
    }
    rec["delta"] = {
        "memory_mb": cur_mem != rec["memory_mb"],
        "view_distance": cur_view != rec["view_distance"],
        "simulation_distance": cur_sim != rec["simulation_distance"],
    }
    rec["any_change"] = any(rec["delta"].values())
    return web.json_response(rec)


async def api_recommend_apply(_: web.Request) -> web.Response:
    """Apply the current recommendation.

    Splits the writes by scope:
      * memory_mb is a GLOBAL add-on option (one JVM runs at a time) — written
        back to the Supervisor.
      * view-distance and simulation-distance are PER-WORLD server.properties
        keys — written to the ACTIVE world's file. (Switching worlds later
        won't inherit them; that's the per-world model.)
    Returns what was applied and where, plus a hint that the JVM needs a
    restart for any of it to take effect."""
    rec = _recommend_settings()
    applied: dict[str, object] = {}
    warnings: list[str] = []

    warn = await _persist_option("memory_mb", rec["memory_mb"])
    if warn:
        warnings.append(f"memory_mb: {warn}")
    else:
        applied["memory_mb"] = rec["memory_mb"]

    # Per-world: write view/sim distance straight into the active world's
    # server.properties. We re-use the property writer's preserve-existing
    # behaviour by reading first, merging, then writing.
    props = _read_properties()
    props["view-distance"] = str(rec["view_distance"])
    props["simulation-distance"] = str(rec["simulation_distance"])
    lines = [
        "# server.properties — active world is the source of truth.",
        "# Gameplay keys are edited here / from the panel and preserved on boot.",
        f"# Last edited via panel (recommend/apply): {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
    ]
    lines.extend(_property_line(k, props[k]) for k in sorted(props))
    tmp = MC_SERVER_DIR / "server.properties.tmp"
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(MC_SERVER_DIR / "server.properties")
    applied["view-distance"] = rec["view_distance"]
    applied["simulation-distance"] = rec["simulation_distance"]

    return web.json_response({
        "ok": True,
        "applied": applied,
        "scope": {
            "memory_mb": "global (add-on option)",
            "view-distance": "active world only",
            "simulation-distance": "active world only",
        },
        "warnings": warnings or None,
        "restart_required": True,
        "note": (
            "Memory change takes effect on the next add-on restart; "
            "view/sim distance on the next JVM restart."
        ),
    })


# ---------------------------------------------------------------------------
# Routes: API — first-run wizard
# ---------------------------------------------------------------------------
# Curated popular-plugin options the wizard can flip on. Kept in sync with
# config.yaml's install_* options + popular-plugins.sh PLUGIN_SLUGS.
_WIZARD_PLUGIN_KEYS = (
    "install_essentialsx", "install_essentialsx_chat", "install_luckperms",
    "install_worldedit", "install_coreprotect", "install_griefprevention",
    "install_mcmmo", "install_chestsort", "install_veinminer", "install_spark",
)


async def api_setup(request: web.Request) -> web.Response:
    """Accept the multi-step first-run wizard's submission.

    The wizard walks the user through nine steps (EULA, server software,
    connectivity, first world basics, players + access, performance,
    plugins, maintenance, review) and POSTs one body here. We split the
    writes by scope:

      * Global add-on options (eula, server_type, active_world, memory_mb,
        install_*) -> Supervisor `/addons/self/options`.
      * Per-world gameplay (gamemode, difficulty, level-type, level-seed,
        pvp, hardcore, online-mode, view-distance, simulation-distance) ->
        the target world's `server.properties`.

    The target world is determined by `active_world` in the body (default
    "default"). If the world directory doesn't exist yet we stage the
    skeleton (plugins/, mods/, backup dir) so the next add-on boot can use
    it without help from world-manager.sh.

    Finally we trigger a Supervisor restart so run.sh re-enters and boots
    the JVM with the new options."""
    body = await request.json()
    if not body.get("eula"):
        return web.json_response({"error": "eula must be accepted"}, status=400)

    warnings: list[str] = []

    # ── Validate inputs up front so a malformed wizard payload can't half-
    # apply (worlds dir created with junk gameplay keys, etc.).
    server_type = body.get("server_type")
    valid_server_types = {"paper", "purpur", "folia", "vanilla", "fabric", "forge"}
    if server_type and server_type not in valid_server_types:
        return web.json_response({"error": "invalid server_type"}, status=400)

    world_name = (body.get("active_world") or "default").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", world_name):
        return web.json_response({"error": "invalid active_world name"}, status=400)

    if "gamemode" in body and body["gamemode"] not in {
        "survival", "creative", "adventure", "spectator",
    }:
        return web.json_response({"error": "invalid gamemode"}, status=400)
    if "difficulty" in body and body["difficulty"] not in {
        "peaceful", "easy", "normal", "hard",
    }:
        return web.json_response({"error": "invalid difficulty"}, status=400)
    if "level_type" in body and body["level_type"] not in _PROP_ENUMS["level-type"]:
        return web.json_response({"error": "invalid level_type"}, status=400)

    # Strict bool validation. Python's `bool("false") is True` (any non-empty
    # string is truthy), so a non-JS caller posting {"hardcore": "false"} used
    # to silently turn hardcore ON. Reject anything that isn't a JSON bool.
    for bool_key in (
        "online_mode", "enable_bedrock_support", "force_gamemode", "pvp",
        "hardcore", "white_list",
    ):
        if bool_key in body and not isinstance(body[bool_key], bool):
            return web.json_response(
                {"error": f"{bool_key} must be true or false"}, status=400,
            )

    memory_mb = body.get("memory_mb")
    if memory_mb is not None:
        try:
            memory_mb = int(memory_mb)
        except (TypeError, ValueError):
            return web.json_response({"error": "memory_mb must be an integer"}, status=400)
        if memory_mb < 512 or memory_mb > 65536:
            return web.json_response({"error": "memory_mb out of range (512-65536)"}, status=400)

    # Per-world integer validation up front so a bad backup interval or
    # spawn-protection value doesn't leave the world half-staged.
    def _bounded_int(key: str, lo: int, hi: int):
        if key not in body:
            return None
        try:
            n = int(body[key])
        except (TypeError, ValueError):
            return f"{key} must be an integer"
        if n < lo or n > hi:
            return f"{key} out of range ({lo}-{hi})"
        return n
    range_err_keys = [
        ("max_players", 1, 1000),
        ("spawn_protection", 0, 10000),
        ("view_distance", 3, 32),
        ("simulation_distance", 3, 32),
        ("backup_interval_minutes", 5, 1440),
        ("backup_keep_count", 1, 500),
    ]
    int_values: dict[str, int] = {}
    for key, lo, hi in range_err_keys:
        v = _bounded_int(key, lo, hi)
        if isinstance(v, str):  # error message
            return web.json_response({"error": v}, status=400)
        if v is not None:
            int_values[key] = v

    # ── Write the GLOBAL options to the add-on.
    global_writes: list[tuple[str, object]] = [("eula", True)]
    if server_type:
        global_writes.append(("server_type", server_type))
    global_writes.append(("active_world", world_name))
    if memory_mb is not None:
        global_writes.append(("memory_mb", memory_mb))
    if "enable_bedrock_support" in body:
        global_writes.append(("enable_bedrock_support", bool(body["enable_bedrock_support"])))
    if "backup_interval_minutes" in int_values:
        global_writes.append(("backup_interval_minutes", int_values["backup_interval_minutes"]))
    if "backup_keep_count" in int_values:
        global_writes.append(("backup_keep_count", int_values["backup_keep_count"]))
    if body.get("auto_restart_schedule"):
        global_writes.append(("auto_restart_schedule", str(body["auto_restart_schedule"])))
    for plugin_key in _WIZARD_PLUGIN_KEYS:
        if plugin_key in body:
            global_writes.append((plugin_key, bool(body[plugin_key])))

    for key, value in global_writes:
        err = await _persist_option(key, value)
        if err:
            warnings.append(f"{key}: {err}")

    # ── Stage the world skeleton + per-world `server.properties`.
    world_dir = _under(MC_WORLDS_DIR, world_name)
    world_dir.mkdir(parents=True, exist_ok=True)
    (world_dir / "plugins").mkdir(exist_ok=True)
    (world_dir / "mods").mkdir(exist_ok=True)
    _under(MC_BACKUPS_ROOT, world_name).mkdir(parents=True, exist_ok=True)

    props_path = world_dir / "server.properties"
    props: dict[str, str] = {}
    if props_path.is_file():
        for line in props_path.read_text().splitlines():
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            props[k.strip()] = v

    # Per-world keys come from the wizard's "first world" + "performance"
    # steps. Coerce types here so the rendered file is valid out of the box.
    def _bool(b: object) -> str:
        return "true" if bool(b) else "false"
    # Sync level-name with the profile name so users see ONE name in every
    # surface (Worlds tab / Server Properties / Minecraft F3 debug).
    props["level-name"] = world_name
    if "gamemode" in body:        props["gamemode"] = str(body["gamemode"])
    if "force_gamemode" in body:  props["force-gamemode"] = _bool(body["force_gamemode"])
    if "difficulty" in body:      props["difficulty"] = str(body["difficulty"])
    if "level_type" in body:      props["level-type"] = str(body["level_type"])
    if "level_seed" in body:
        # `str(None) or ""` is the literal string "None" (truthy) — guard
        # the JSON-null case so a missing seed doesn't get written as "None".
        seed = body["level_seed"]
        props["level-seed"] = "" if seed is None else str(seed)
    if "pvp" in body:             props["pvp"] = _bool(body["pvp"])
    if "hardcore" in body:        props["hardcore"] = _bool(body["hardcore"])
    if "white_list" in body:      props["white-list"] = _bool(body["white_list"])
    if "max_players" in int_values:
        props["max-players"] = str(int_values["max_players"])
    if "spawn_protection" in int_values:
        props["spawn-protection"] = str(int_values["spawn_protection"])
    if "view_distance" in int_values:
        props["view-distance"] = str(int_values["view_distance"])
    if "simulation_distance" in int_values:
        props["simulation-distance"] = str(int_values["simulation_distance"])
    if "online_mode" in body:
        props["online-mode"] = _bool(body["online_mode"])
        # Offline-mode safety: enforce-secure-profile must be off or every
        # client is kicked. (setup-server-properties.sh enforces this on
        # boot too — belt-and-suspenders.)
        if not body["online_mode"]:
            props["enforce-secure-profile"] = "false"

    lines = [
        "# server.properties — staged by the BRUH first-run wizard.",
        f"# Wizard run: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
    ]
    lines.extend(f"{k}={v}" for k, v in sorted(props.items()))
    props_path.write_text("\n".join(lines) + "\n")

    # ── Drop the setup-completed marker before we restart, so even if
    # something downstream wipes /data/options.json's eula key, the wizard
    # never reappears on this install. The marker survives upgrades
    # (persisted under /data) and is only cleared on add-on uninstall.
    try:
        SETUP_MARKER.parent.mkdir(parents=True, exist_ok=True)
        SETUP_MARKER.write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    except OSError as e:
        warnings.append(f"setup-marker: {e}")

    # ── Restart the add-on so run.sh boots the JVM with the new options.
    restart_err = await _supervisor_restart_self()
    if restart_err:
        warnings.append(f"restart: {restart_err}")

    return web.json_response({
        "ok": not warnings,
        "warnings": warnings or None,
        "world": world_name,
        "message": (
            f"Setup complete — staged '{world_name}' and restarting the "
            f"add-on. The panel will be unreachable for ~30 seconds while "
            f"the server boots."
        ),
    })


# ---------------------------------------------------------------------------
# Routes: API — commands / player management
# ---------------------------------------------------------------------------
async def api_command(request: web.Request) -> web.Response:
    body = await request.json()
    command = str(body.get("command", "")).strip().lstrip("/")
    if not command:
        return web.json_response({"error": "command required"}, status=400)
    try:
        reply = await _rcon_answer(command)
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": str(exc)}, status=500)
    return web.json_response({"reply": reply})


async def api_say(request: web.Request) -> web.Response:
    body = await request.json()
    message = str(body.get("message", "")).strip()
    if not message:
        return web.json_response({"error": "message required"}, status=400)
    message = message.replace("\n", " ")[:256]
    try:
        reply = await _rcon_command(f"say {message}")
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": str(exc)}, status=500)
    return web.json_response({"reply": reply})


_PLAYER_ACTIONS = {
    "op": lambda n: f"op {n}",
    "deop": lambda n: f"deop {n}",
    "kick": lambda n: f"kick {n}",
    "ban": lambda n: f"ban {n}",
    "pardon": lambda n: f"pardon {n}",
    "whitelist_add": lambda n: f"whitelist add {n}",
    "whitelist_remove": lambda n: f"whitelist remove {n}",
}


async def api_player_action(request: web.Request) -> web.Response:
    name = request.match_info.get("name", "")
    action = request.match_info.get("action", "")
    if not VALID_PLAYER_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    cmd_factory = _PLAYER_ACTIONS.get(action)
    if not cmd_factory:
        return web.json_response({"error": "unknown action"}, status=400)
    try:
        reply = await _rcon_command(cmd_factory(name))
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": str(exc)}, status=500)
    return web.json_response({"reply": reply})


# ---------------------------------------------------------------------------
# Routes: API — lifecycle / backups
# ---------------------------------------------------------------------------
async def api_restart(_: web.Request) -> web.Response:
    # restart_requested makes run.sh relaunch even with auto_restart_on_crash off.
    flag = MC_PANEL_STATE / "restart_requested"
    try:
        flag.write_text("panel")
        await asyncio.to_thread(save_and_stop, RCON_HOST, _rcon_password(), RCON_PORT)
        return web.json_response({"ok": True, "note": "server stopping; run.sh will restart"})
    except Exception as exc:  # noqa: BLE001
        flag.unlink(missing_ok=True)
        return web.json_response({"error": f"{exc} It was not restarted."}, status=500)


async def api_stop(_: web.Request) -> web.Response:
    # Keeps run.sh from starting the server again, so it goes when the server
    # was not asked: left there, the next restart would be the end of it.
    flag = MC_PANEL_STATE / "no_restart"
    try:
        flag.write_text("1")
        await asyncio.to_thread(save_and_stop, RCON_HOST, _rcon_password(), RCON_PORT)
        return web.json_response({"ok": True})
    except Exception as exc:  # noqa: BLE001
        flag.unlink(missing_ok=True)
        return web.json_response({"error": f"{exc} It was not stopped."}, status=500)


async def api_backup(_: web.Request) -> web.Response:
    proc = await asyncio.create_subprocess_exec(
        str(SCRIPTS_DIR / "backup.sh"),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "BACKUP_KIND": "manual"},
    )
    out_bytes, _ = await proc.communicate()
    text = out_bytes.decode("utf-8", "replace")[-4096:]
    body: dict = {"ok": proc.returncode == 0, "output": text}
    if proc.returncode != 0:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        body["error"] = "The backup did not finish: " + (
            lines[-2] if len(lines) > 1 and lines[-1].endswith("FAILED")
            else (lines[-1] if lines else f"backup.sh exited {proc.returncode}"))
    return web.json_response(body)


PLAYS_CAP = 4000


def _plays_since(since: float) -> tuple[list[dict], int]:
    """Every join and leave this world's journal recorded from `since` on
    (`t`, `player`), oldest first: when somebody was on, which a snapshot
    taken on the hour cannot say. And from when on that is all of them: the
    journal began with some version of this add-on, and the list has an end."""
    journal = _world().journal
    first = journal.day_of(since)
    out: list[dict] = []
    days = sorted(journal.days(limit=400))
    began = (time.mktime(time.strptime(days[0], "%Y-%m-%d")) if days else time.time())
    for day in (d for d in days if d >= first):
        for ev in journal.events(day):
            t = ev.get("t")
            if (ev.get("kind") in ("join", "leave") and isinstance(t, (int, float))
                    and t >= since and isinstance(ev.get("player"), str)
                    and VALID_PLAYER_NAME.match(ev["player"])):
                out.append({"t": int(t), "player": ev["player"]})
    if len(out) > PLAYS_CAP:
        out = out[-PLAYS_CAP:]
        began = out[0]["t"]
    return out, int(began)


async def _history_bytes(git_dir: Path) -> int | None:
    """How much disk space the snapshot history takes, as git counts it."""
    rc, out = await _run("git", "-C", str(git_dir), "count-objects", "-v")
    sizes = re.findall(r"^size(?:-pack)?: (\d+)$", out, re.M)
    return sum(map(int, sizes)) * 1024 if rc == 0 and sizes else None


async def api_backups_list(request: web.Request) -> web.Response:
    result: dict = {"git": [], "archives": []}
    try:
        tz = max(-900, min(900, int(request.query.get("tz") or 0)))
    except ValueError:
        tz = 0

    git_dir = MC_BACKUP_DIR / "git"
    if (git_dir / ".git").is_dir():
        proc = await asyncio.create_subprocess_exec(
            "git", "-C", str(git_dir), "log",
            "--pretty=format:%x1e%H%x1f%ct%x1f%s%x1f%b",
            "-n", str(snapshots.READ_LIMIT),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out_b, _ = await proc.communicate()
        for rec in out_b.decode("utf-8", "replace").split("\x1e"):
            parts = rec.strip("\n").split("\x1f")
            if len(parts) == 4:
                # The kind and player count, read the way pruning reads them.
                kind, players = snapshots.record(parts[3])
                # Who was on and the world's size are written from 2026-12
                # on; an older snapshot has neither (None: not recorded).
                who = re.search(r"^Players online names: (.{1,2000})$", parts[3], re.M)
                size = re.search(r"^World size: (\d{1,15})$", parts[3], re.M)
                holds = re.search(r"^Holds: world, ", parts[3], re.M)
                names = None
                if players == 0:
                    names = []
                elif who:
                    names = [n.strip() for n in who.group(1).split(",")
                             if VALID_PLAYER_NAME.match(n.strip())]
                result["git"].append({
                    "sha": parts[0], "ts": int(parts[1]), "subject": parts[2],
                    "kind": kind,
                    "players": players,
                    "online": names,
                    "size": int(size.group(1)) if size else None,
                    "world_only": not holds,
                    **snapshots.named(parts[3]),
                })
        # Listed, not deleted: quiet stretches fold into one row a day,
        # never across a join or leave the journal recorded.
        oldest = result["git"][-1]["ts"] if result["git"] else time.time()
        plays, known_from = await asyncio.to_thread(_plays_since, oldest - 86400)
        result.update(snapshots.listing(result["git"], tz,
                                        len(result["git"]) >= snapshots.READ_LIMIT,
                                        plays=plays))
        # The days between two listed days say who played in them (#2361), as
        # far back as that is known.
        result["plays"] = plays
        result["plays_from"] = known_from
        result["git_bytes"] = await _history_bytes(git_dir)

    archives_dir = MC_BACKUP_DIR / "archives"
    if archives_dir.is_dir():
        for p in sorted(archives_dir.glob("world-*.tar.gz"), reverse=True):
            stat = p.stat()
            result["archives"].append({
                "name": p.name, "size": stat.st_size, "ts": int(stat.st_mtime),
                "world_only": not await asyncio.to_thread(_archive_has_extras, p),
            })
    return web.json_response(result)


def _archive_has_extras(path: Path) -> bool:
    """Whether an archive holds more than the world: backup.sh writes that first."""
    try:
        with tarfile.open(path, "r|gz") as tar:
            first = tar.next()
        return first is not None and first.name.split("/")[0] == world_extras.EXTRAS
    except (OSError, EOFError, tarfile.TarError, zlib.error):
        return False


async def _backup_before_restore() -> str:
    """Save the world as it is now, so a restore can itself be undone.

    Returns '' when the backup finished (or there was no change to keep:
    the newest snapshot already holds this state), else the reason, and
    then nothing is restored.
    """
    # backup.sh prunes nothing on this kind, so the snapshot or archive
    # about to be restored is still there afterwards.
    proc = await asyncio.create_subprocess_exec(
        str(SCRIPTS_DIR / "backup.sh"),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "BACKUP_KIND": "before a restore"})
    out_b, _ = await proc.communicate()
    if proc.returncode == 0:
        return ""
    lines = [ln.strip() for ln in out_b.decode("utf-8", "replace").splitlines() if ln.strip()]
    if len(lines) > 1 and lines[-1].endswith("FAILED"):
        lines.pop()
    why = re.sub(r"^\[backup [^\]]*\]\s*(ERROR:\s*)?", "", lines[-1]) if lines else ""
    return f"The world as it is now could not be saved first, so nothing was restored. {why}".strip()


async def api_restore(request: web.Request) -> web.Response:
    ref = request.match_info["ref"]
    # Accept either a git SHA (40 hex) or an archive basename
    is_git = bool(re.fullmatch(r"[0-9a-f]{7,40}", ref))
    # Bounded repetition, not `+`: the name is a URL segment a caller picks,
    # and an unbounded run of word characters in front of a literal suffix
    # is what makes a failed match cost more than the string is long. No
    # archive this writes comes close to 64 characters.
    if not is_git and not re.fullmatch(r"world-[\w-]{1,64}\.tar\.gz", ref):
        return web.json_response({"error": "unrecognised backup ref"}, status=400)
    if not is_git and not _under(MC_BACKUP_DIR, "archives", ref).is_file():
        return web.json_response({"error": "archive not found"}, status=404)
    # The Backups tab promises the present is kept (#1813): a backup first,
    # and no restore when it fails.
    why = await _backup_before_restore()
    if why:
        return web.json_response({"error": why}, status=409)
    async with _backup_lock(MC_BACKUP_DIR):
        return await _restore(ref, _stage_git if is_git else _stage_archive)


@contextlib.asynccontextmanager
async def _backup_lock(folder: Path):
    """The lock backup.sh holds for a whole run (`.backup.lock`), so no backup
    reads or packs the world while its folders are being changed."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".backup.lock", "a") as fh:
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                (folder / ".backup.wanted").touch()  # tidy-backups.sh lets go at once
                await asyncio.sleep(0.5)
        yield


class RestoreError(Exception):
    """Why nothing was restored, as the person reads it."""


_DIMENSIONS = ("", "_nether", "_the_end")


def _snapshot_level(names: list[str], *preferred: str) -> str | None:
    """Which of a snapshot's folders with a level.dat is the world itself.

    A backup from before a rename holds the folder under its old name, so
    the current level-name only comes second. Paper's dimension folders have
    a level.dat of their own and are never the world.
    """
    for name in preferred:
        if name in names:
            return name
    worlds = [n for n in names
              if not any(n.endswith(s) and n[:-len(s)] in names for s in _DIMENSIONS[1:])]
    return worlds[0] if len(worlds) == 1 else None


async def _run(*args: str, env: dict | None = None) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, **(env or {})})
    out_b, _ = await proc.communicate()
    return proc.returncode or 0, out_b.decode("utf-8", "replace")


async def _stage_git(sha: str, stage: Path) -> str:
    """Write a snapshot's world folders, and what it holds beside them, into
    `stage`; the world's folder name.

    With an index and a work tree of its own, so the backup repository keeps
    the files and the index it has.
    """
    repo = ("git", "--git-dir", str(MC_BACKUP_DIR / "git" / ".git"))
    rc, out = await _run(*repo, "ls-tree", "-d", "--name-only", "-z", sha)
    if rc != 0:
        raise RestoreError("That snapshot is not in the backup repository.")
    folders = [n for n in out.split("\0") if n]
    names = []
    for name in folders:
        rc, _ = await _run(*repo, "cat-file", "-e", f"{sha}:{name}/level.dat")
        if rc == 0:
            names.append(name)
    rc, props = await _run(*repo, "show", f"{sha}:_config/server.properties")
    then = re.search(r"^level-name=(.*)$", props, re.M) if rc == 0 else None
    level = _snapshot_level(names, _unescape_java_property(then.group(1)) if then else "",
                            _level_name())
    if level is None:
        raise RestoreError("That snapshot holds no world (no level.dat).")
    wanted = [f for f in (*(level + s for s in _DIMENSIONS), world_extras.EXTRAS)
              if f in folders]
    rc, out = await _run(*repo, "ls-tree", "-r", "-l", sha, "--", *wanted)
    sizes = re.findall(r"^\S+ blob \S+ +(\d+)\t", out, re.M)
    need, free = sum(map(int, sizes)), shutil.disk_usage(stage).free
    if need + 200 * 1024 * 1024 > free:
        raise RestoreError(f"There is not enough free disk space: the snapshot needs "
                           f"{need / 1e9:.1f} GB and {free / 1e9:.1f} GB is free.")
    rc, out = await _run(*repo, "--work-tree", str(stage / "new"), "--literal-pathspecs",
                         "checkout", sha, "--", *wanted,
                         env={"GIT_INDEX_FILE": str(stage / "index")})
    if rc != 0:
        raise RestoreError(f"The snapshot could not be read: {out.strip()[-300:]}")
    return level


async def _stage_archive(name: str, stage: Path) -> str:
    """Unpack an archive into `stage`; the world's folder name."""
    rc, out = await _run("tar", "-xzf", str(_under(MC_BACKUP_DIR, "archives", name)),
                         "-C", str(stage / "new"))
    if rc != 0:
        raise RestoreError(f"The archive could not be unpacked: {out.strip()[-300:]}")
    level = _snapshot_level(sorted(p.parent.name for p in (stage / "new").glob("*/level.dat")),
                            _level_name())
    if level is None:
        raise RestoreError("That archive holds no world (no level.dat).")
    return level


def _swap_worlds(stage: Path, was: str, now: str) -> None:
    """Put the staged folders where the live ones are, and the settings and
    records staged with them (world_extras.py) over the live files. The live
    ones move into `stage` first, a dimension the snapshot does not have
    included, and an error moves everything back. Cut off half way, run.sh does
    that at the next start: `old` is there for as long as the swap is not
    finished, with an empty folder for a dimension the world did not have;
    `old_files` has the files, laid out as in the server folder, and `added`
    names the ones there were none of."""
    moved: list[tuple[Path, Path]] = []
    (stage / "old").mkdir()
    try:
        for suffix in _DIMENSIONS:
            live, staged = MC_SERVER_DIR / (now + suffix), stage / "new" / (was + suffix)
            aside = stage / "old" / (now + suffix)
            if staged.exists() and not live.exists():
                aside.mkdir()
            for src, dst in ((live, aside), (staged, live)):
                if src.exists():
                    os.rename(src, dst)
                    moved.append((dst, src))
        extras = stage / "new" / world_extras.EXTRAS
        if extras.is_dir():
            pairs, gone = world_extras.restore_plan(extras, MC_SERVER_DIR, was, now)
            (stage / "added").write_text("".join(
                f"{live.relative_to(MC_SERVER_DIR)}\0" for _, live in pairs if not live.exists()))
            swaps = []
            for staged, live in [*((None, live) for live in gone), *pairs]:
                if live.exists():
                    swaps.append((live, stage / "old_files" / live.relative_to(MC_SERVER_DIR)))
                if staged is not None:
                    swaps.append((staged, live))
            for src, dst in swaps:
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.rename(src, dst)
                moved.append((dst, src))
        os.rename(stage / "old", stage / "done")
    except OSError:
        for src, dst in reversed(moved):
            os.rename(src, dst)
        raise


async def _restore(ref: str, stage_from) -> web.Response:
    # Unpacked beside the world while the server still runs: a snapshot that
    # cannot be read, or a full disk, then costs nobody anything.
    stage = Path(tempfile.mkdtemp(prefix=".restore-", dir=MC_SERVER_DIR))
    try:
        (stage / "new").mkdir()
        was = await stage_from(ref, stage)
        if not await _stop_and_hold("restore"):
            raise RestoreError("The server did not stop in time. Try again in a minute.")
        try:
            await asyncio.to_thread(_swap_worlds, stage, was, _level_name())
            if _ATLAS["atlas"] is not None:
                await asyncio.to_thread(_ATLAS["atlas"].world_changed)
        finally:
            _release_hold()
    except RestoreError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except OSError as exc:
        return web.json_response({"error": f"The world's files could not be changed: {exc}"},
                                 status=500)
    finally:
        # A folder that could not go back is the only copy: run.sh tries again.
        left = [*(stage / "old").glob("*/*")]
        if (stage / "old").is_dir():
            left += [p for p in (stage / "old_files").rglob("*") if p.is_file()]
        if not left:
            await asyncio.to_thread(shutil.rmtree, stage, True)
    return web.json_response({"ok": True, "restored": ref})


# ---------------------------------------------------------------------------
# Routes: API — log streaming (SSE)
# ---------------------------------------------------------------------------
async def api_logs_sse(request: web.Request) -> web.StreamResponse:
    resp = web.StreamResponse(status=200, reason="OK", headers={
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })
    await resp.prepare(request)

    log_path = MC_CONSOLE_LOG
    last_size = 0
    if log_path.is_file():
        last_size = max(0, log_path.stat().st_size - 16_384)

    while not request.transport or not request.transport.is_closing():
        try:
            if log_path.is_file():
                size = log_path.stat().st_size
                if size < last_size:
                    last_size = 0  # log rotated
                if size > last_size:
                    async with aiofiles.open(log_path, mode="r", errors="replace") as f:
                        await f.seek(last_size)
                        chunk = await f.read(size - last_size)
                    last_size = size
                    for line in chunk.splitlines():
                        if _is_rcon_noise(line):
                            continue
                        payload = json.dumps({"line": line, "ts": time.time()})
                        await resp.write(f"data: {payload}\n\n".encode())
            await asyncio.sleep(1.0)
        except (ConnectionResetError, asyncio.CancelledError):
            break
        except Exception:  # noqa: BLE001
            await asyncio.sleep(2.0)
    return resp


# ---------------------------------------------------------------------------
# Routes: API — server-update / plugins
# ---------------------------------------------------------------------------
async def api_server_update(_: web.Request) -> web.Response:
    proc = await asyncio.create_subprocess_exec(
        str(SCRIPTS_DIR / "download-server.sh"),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ},
    )
    out_b, _ = await proc.communicate()
    return web.json_response({
        "ok": proc.returncode == 0,
        "output": out_b.decode("utf-8", "replace")[-4096:],
    })


async def api_plugin_install(request: web.Request) -> web.Response:
    body = await request.json()
    url = str(body.get("url", "")).strip()
    name = str(body.get("name", "")).strip()
    if not url.startswith(("https://", "http://")):
        return web.json_response({"error": "url must be http(s)"}, status=400)
    # Guard the optional on-disk filename against path traversal — it's passed
    # straight to install-plugin.sh which writes into plugins/.
    if name and ("/" in name or "\\" in name or ".." in name):
        return web.json_response({"error": "invalid name"}, status=400)
    args = [str(SCRIPTS_DIR / "install-plugin.sh"), url]
    if name:
        args.append(name)
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    out_b, _ = await proc.communicate()
    if proc.returncode == 0:
        _note_change("added", "plugin",
                     addons._title_from_file(name or url.rsplit("/", 1)[-1].split("?", 1)[0]))
    return web.json_response({
        "ok": proc.returncode == 0,
        "output": out_b.decode("utf-8", "replace"),
    })


async def api_plugin_list(_: web.Request) -> web.Response:
    plugins_dir = MC_SERVER_DIR / "plugins"
    if not plugins_dir.is_dir():
        return web.json_response({"plugins": []})
    entries = []
    for jar in sorted(plugins_dir.glob("*.jar")):
        stat = jar.stat()
        entries.append({"name": jar.name, "size": stat.st_size, "mtime": int(stat.st_mtime)})
    return web.json_response({"plugins": entries})


# ---------------------------------------------------------------------------
# Routes: API — switchable server profiles ("worlds")
# ---------------------------------------------------------------------------
MC_WORLDS_DIR = Path(os.environ.get("MC_WORLDS_DIR", "/config/minecraft-worlds"))
WORLD_MANAGER = SCRIPTS_DIR / "world-manager.sh"
VALID_WORLD_NAME = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


async def _run_world_manager(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        str(WORLD_MANAGER), *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    out_b, _ = await proc.communicate()
    return proc.returncode or 0, out_b.decode("utf-8", "replace")


# Per-world settings the Worlds tab summarises in each row. Surfacing these
# at-a-glance makes it obvious that gameplay settings are PER-WORLD — when
# you switch to "creative_one" you're getting *that world's* gamemode +
# difficulty, not whatever you last set on a different world. Helps users
# whose mental model expected global settings.
_WORLD_LIST_PROP_KEYS = (
    "gamemode", "difficulty", "level-type", "level-name",
    "online-mode", "white-list",
)


def _read_world_props(name: str) -> dict[str, str]:
    """Read just the highlight keys from `<MC_WORLDS_DIR>/<name>/server.properties`
    for display in the Worlds tab. Returns an empty dict if the world has
    no properties file yet (a freshly-created world before its first boot)."""
    path = _under(MC_WORLDS_DIR, name, "server.properties")
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    try:
        for line in path.read_text().splitlines():
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k = k.strip()
            if k in _WORLD_LIST_PROP_KEYS:
                out[k] = _unescape_java_property(v)
    except OSError:
        # A world whose server.properties will not read is listed with whatever
        # defaults the caller already holds.
        pass
    return out


def _world_last_played(name: str, settings: dict) -> int | None:
    """When someone was last on in this world: the newest of its players'
    saved data, which the server writes while they play and as they leave,
    so it is the same date the Players tab gives as "Last on". Not level.dat,
    which every autosave rewrites with nobody on (#2071). None when nobody
    has played in it yet."""
    level = settings.get("level-name") or "world"
    try:
        root = _under(MC_WORLDS_DIR, name, level)
    except web.HTTPBadRequest:
        return None
    newest = 0.0
    for pattern in ("playerdata/*.dat", "players/data/*.dat"):
        for path in root.glob(pattern):
            try:
                newest = max(newest, path.stat().st_mtime)
            except OSError:
                continue
    return int(newest) if newest else None


async def api_worlds_list(_: web.Request) -> web.Response:
    rc, out = await _run_world_manager("list")
    worlds: list[dict] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) not in (3, 4):
            continue
        try:
            name = parts[0]
            # The world itself (world, nether, end), as a backup measures it;
            # the profile's size also holds the server and its plugins (#1982).
            world_bytes = int(parts[3]) if len(parts) == 4 and parts[3].isdigit() else None
            marker = _read_world_curated(name)
            settings = _read_world_props(name)
            worlds.append({
                "name": name,
                "size_bytes": int(parts[1]),
                "world_bytes": world_bytes,
                "active": parts[2] == "true",
                "settings": settings,
                "last_played": _world_last_played(name, settings),
                "curated": (
                    {"id": marker.get("id"), "name": marker.get("name"),
                     "version": marker.get("version")}
                    if marker else None
                ),
            })
        except ValueError:
            continue
    # Also surface the active name even when the world list is empty.
    rc2, active = await _run_world_manager("active")
    return web.json_response({
        "worlds": worlds,
        "active": active.strip() if rc2 == 0 else None,
    })


async def api_worlds_create(request: web.Request) -> web.Response:
    """Stage a new world. The minimal body is `{name, seed?}` (the old shape
    still works), but the 1.13.0 new-world wizard POSTs a richer body with
    `gamemode`, `force_gamemode`, `difficulty`, `level_type`, `pvp`,
    `hardcore`, `max_players`, `white_list`, `spawn_protection`. Those keys
    are written into the new world's `server.properties` so the world boots
    with the user's gameplay choices already in place — no second trip to
    the Server Properties tab needed."""
    body = await request.json()
    name = str(body.get("name", "")).strip()
    seed = str(body.get("seed", "")).strip()
    if not VALID_WORLD_NAME.match(name):
        return web.json_response({"error": "invalid name (1-32 chars, A-Z a-z 0-9 _ -)"}, status=400)

    # Same enum / bool / int-range validation as the first-run wizard so the
    # new-world flow can't push a malformed value into server.properties.
    if "gamemode" in body and body["gamemode"] not in _PROP_ENUMS["gamemode"]:
        return web.json_response({"error": "invalid gamemode"}, status=400)
    if "difficulty" in body and body["difficulty"] not in _PROP_ENUMS["difficulty"]:
        return web.json_response({"error": "invalid difficulty"}, status=400)
    if "level_type" in body and body["level_type"] not in _PROP_ENUMS["level-type"]:
        return web.json_response({"error": "invalid level_type"}, status=400)
    for bool_key in ("force_gamemode", "pvp", "hardcore", "white_list"):
        if bool_key in body and not isinstance(body[bool_key], bool):
            return web.json_response(
                {"error": f"{bool_key} must be true or false"}, status=400,
            )
    int_values: dict[str, int] = {}
    for key, lo, hi in (("max_players", 1, 1000), ("spawn_protection", 0, 10000)):
        if key in body:
            try:
                n = int(body[key])
            except (TypeError, ValueError):
                return web.json_response({"error": f"{key} must be an integer"}, status=400)
            if n < lo or n > hi:
                return web.json_response({"error": f"{key} out of range ({lo}-{hi})"}, status=400)
            int_values[key] = n

    rc, out = await _run_world_manager("create", name, seed) if seed else await _run_world_manager("create", name)
    if rc != 0:
        return web.json_response({"error": out.strip()}, status=400)

    # Stage gameplay settings into the new world's server.properties so the
    # first boot uses them. We READ what world-manager just wrote (it stages
    # a minimal file with level-name + optional level-seed), MERGE in the
    # wizard's choices, then re-write. setup-server-properties.sh on boot
    # preserves these (its seed-if-absent rule only adds keys that are
    # missing — ours are present so they stay).
    props_path = _under(MC_WORLDS_DIR, name, "server.properties")
    existing: dict[str, str] = {}
    if props_path.is_file():
        for line in props_path.read_text().splitlines():
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            existing[k.strip()] = v

    def _bool(b: object) -> str:
        return "true" if bool(b) else "false"
    # Match level-name to the profile name so users see ONE name everywhere
    # (Worlds tab, Server Properties, in-game F3 debug). Pre-1.13 left
    # level-name=world by default, so a profile "WORLD_3" had its save at
    # WORLD_3/world/ — confusing because the panel's "world name" didn't
    # match what Minecraft displayed.
    existing["level-name"] = name
    if "gamemode" in body:        existing["gamemode"] = str(body["gamemode"])
    if "force_gamemode" in body:  existing["force-gamemode"] = _bool(body["force_gamemode"])
    if "difficulty" in body:      existing["difficulty"] = str(body["difficulty"])
    if "level_type" in body:      existing["level-type"] = str(body["level_type"])
    if "pvp" in body:             existing["pvp"] = _bool(body["pvp"])
    if "hardcore" in body:        existing["hardcore"] = _bool(body["hardcore"])
    if "white_list" in body:      existing["white-list"] = _bool(body["white_list"])
    if "max_players" in int_values:
        existing["max-players"] = str(int_values["max_players"])
    if "spawn_protection" in int_values:
        existing["spawn-protection"] = str(int_values["spawn_protection"])

    if existing:
        lines = [
            f"# server.properties — staged by the new-world wizard "
            f"({time.strftime('%Y-%m-%dT%H:%M:%S%z')})",
        ]
        lines.extend(f"{k}={v}" for k, v in sorted(existing.items()))
        props_path.write_text("\n".join(lines) + "\n")

    return web.json_response({"ok": True, "name": name, "output": out})


async def api_worlds_switch(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    if not VALID_WORLD_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    rc, out = await _run_world_manager("switch", name)
    if rc != 0:
        return web.json_response({"error": out.strip()}, status=400)

    # Curated worlds (e.g. Drehmal) require a specific server software +
    # Minecraft version and need Bedrock support on so the iPads can join.
    # Those are GLOBAL add-on options (one JVM at a time), so apply them now —
    # before the restart below — from the world's .curated.json marker.
    curated_warnings: list[str] = []
    curated = _read_world_curated(name)
    if curated:
        pins: list[tuple[str, object]] = []
        if curated.get("server_type"):
            pins.append(("server_type", str(curated["server_type"])))
        if curated.get("minecraft_version"):
            pins.append(("minecraft_version", str(curated["minecraft_version"])))
        if curated.get("requires_bedrock_support"):
            pins.append(("enable_bedrock_support", True))
        await _remember_pinned(dict(pins))
        for key, value in pins:
            err = await _persist_option(key, value)
            if err:
                curated_warnings.append(f"{key}: {err}")
        put_back: dict[str, object] = {}
    else:
        put_back = await _put_back_pinned()

    # The active_world add-on option is now updated, but we still need the
    # `/config/minecraft` symlink repointed at the new profile — that happens
    # in `ensure_worlds_layout` inside `main()` of run.sh, which only runs
    # when the add-on CONTAINER restarts (not when the JVM alone restarts).
    # The header "Restart" button just RCON-stops the JVM and lets
    # run_server_loop relaunch it in the same container, so the symlink
    # never changes — users saw the same world keep loading.
    #
    # Trigger a full add-on restart via the Supervisor so the switch
    # actually takes effect without a second manual step. The Supervisor
    # queues the restart and returns immediately, so this response still
    # makes it back to the browser before the panel goes down.
    restart_err = await _supervisor_restart_self()
    if restart_err:
        return web.json_response({
            "ok": True,
            "warning": (
                f"active_world set to '{name}', but auto-restart failed: "
                f"{restart_err}. Click Restart on the HA add-on page to "
                f"activate the switch."
            ),
        })
    msg = (
        f"Switched to '{name}'. The add-on is restarting now — "
        f"this panel will be unreachable for ~30 seconds while the new "
        f"world loads."
    )
    if curated:
        pinned = []
        if curated.get("server_type"):
            pinned.append(str(curated["server_type"]))
        if curated.get("minecraft_version"):
            pinned.append(str(curated["minecraft_version"]))
        if pinned:
            msg += f" Pinned the server to {' '.join(pinned)} and enabled Bedrock for this world."
    if put_back:
        msg += (" The options the featured world had changed are as they were before it: "
                + ", ".join(f"{k} {json.dumps(v)}" for k, v in put_back.items()) + ".")
    return web.json_response({
        "ok": True,
        "message": msg,
        "curated_warnings": curated_warnings or None,
    })


def _server_running() -> bool:
    """Whether the launcher, and so the JVM it waits for, is there."""
    try:
        os.kill(int((MC_PANEL_STATE / "launcher.pid").read_text().strip()), 0)
    except PermissionError:
        return True      # there, and not ours to signal
    except (OSError, ValueError):
        return False
    return True


async def _stop_and_hold(why: str, timeout: float = 90.0) -> bool:
    """Stop the server and keep run.sh from starting it again until
    `_release_hold`. True once the JVM has saved and exited; False when it did
    not in time, and then nothing is held."""
    (MC_PANEL_STATE / "hold_restart").write_text(why)
    # run.sh relaunches on this even with auto_restart_on_crash off.
    flag = MC_PANEL_STATE / "restart_requested"
    flag.write_text(why)
    # run.sh may just have looked for the hold and be launching.
    await asyncio.sleep(1)
    deadline = time.monotonic() + timeout
    asked = False
    while _server_running():
        if time.monotonic() > deadline:
            _release_hold()
            if not asked:       # one that was asked still stops, only later
                flag.unlink(missing_ok=True)
            return False
        if not asked:
            try:
                await _rcon_command("stop")
                asked = True
            except Exception:  # noqa: BLE001 - a starting server opens RCON later
                await asyncio.sleep(2)
        await asyncio.sleep(0.5)
    return True


def _release_hold() -> None:
    (MC_PANEL_STATE / "hold_restart").unlink(missing_ok=True)


async def api_worlds_rename(request: web.Request) -> web.Response:
    """Rename a world. `{"new_name": "..."}`.

    The world manager moves the folders (world, level folders, level-name,
    backups, the /config/minecraft link) and undoes itself on a failure. The
    active world is also open in the running server, so the server is stopped
    first, run.sh is told to hold its restart (`hold_restart`) while the move
    happens, the `active_world` add-on option is pointed at the new name, and
    the whole add-on restarts so every path is read afresh."""
    old = request.match_info["name"]
    try:
        body = await request.json()
    except ValueError:
        body = {}
    new = str((body or {}).get("new_name") or "").strip() if isinstance(body, dict) else ""
    return await _rename_world(old, new)


async def _rename_world(old: str, new: str, display: str = "") -> web.Response:
    """The rename itself; `display`, when given, becomes the world's MOTD
    (the name the server list shows), which may hold what a folder cannot."""
    if not VALID_WORLD_NAME.match(old):
        return web.json_response({"error": "invalid name"}, status=400)
    if not VALID_WORLD_NAME.match(new):
        return web.json_response({
            "error": "The new name must be 1-32 characters: letters, digits, _ and -."},
            status=400)
    if new == old:
        return web.json_response({"error": "That is already the name."}, status=400)
    if not _under(MC_WORLDS_DIR, old).is_dir():
        return web.json_response({"error": f"There is no world called '{old}'."}, status=404)
    if _under(MC_WORLDS_DIR, new).exists():
        return web.json_response({"error": f"A world called '{new}' already exists."}, status=409)

    rc, active = await _run_world_manager("active")
    is_active = rc == 0 and active.strip() == old
    if is_active and not await _stop_and_hold("rename"):
        return web.json_response({
            "error": "The server did not stop in time, so nothing was renamed."},
            status=500)

    async with _backup_lock(_under(MC_BACKUPS_ROOT, old)):
        rc, out = await _run_world_manager("rename", old, new)
    if rc != 0:
        if is_active:
            _release_hold()
        status = 409 if "already exists" in out else 400 if rc == 2 else 500
        return web.json_response({"error": out.strip()[-400:]}, status=status)

    if display:
        try:
            _set_property_in(_under(MC_WORLDS_DIR, new, "server.properties"), "motd", display)
        except OSError as exc:
            logging.warning("rename: could not set the MOTD: %s", _for_log(str(exc)))
    if not is_active:
        return web.json_response({"ok": True, "folder": new, "display_name": display or new,
                                  "message": f"Renamed '{old}' to '{new}'."})

    err = await _persist_option("active_world", new)
    if err:
        # The add-on option still names the old world, so put the folders back.
        undo_rc, undo_out = await _run_world_manager("rename", new, old)
        _release_hold()
        tail = "" if undo_rc == 0 else f" Putting it back also failed: {undo_out.strip()[-200:]}"
        return web.json_response({
            "error": f"Could not save the new name in the add-on options ({err}), "
                     f"so the world was not renamed.{tail}"}, status=500)
    restart_err = await _supervisor_restart_self()
    if restart_err:
        _release_hold()
        return web.json_response({
            "ok": True,
            "warning": f"Renamed '{old}' to '{new}', but the add-on could not restart itself "
                       f"({restart_err}). Restart the add-on from its Home Assistant page."})
    return web.json_response({
        "ok": True, "folder": new, "display_name": display or new,
        "message": f"Renamed '{old}' to '{new}'. The add-on is restarting now - "
                   "this panel will be unreachable for about 30 seconds."})


def world_folder_name(name: str) -> str:
    """A folder name for a world name a person said: 'Our World' is
    'Our_World', because a world folder holds letters, digits, _ and -
    only (world-manager.sh, the active_world option's schema)."""
    folder = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "").strip()).strip("_-")
    return folder[:32]


def _set_property_in(path: Path, key: str, value: str) -> None:
    """Set one key in a server.properties, keeping every other line."""
    value = str(value).replace("\n", " ").replace("\r", " ").strip()[:120]
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        lines = []
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == key and not line.startswith("#"):
            if not done:
                out.append(f"{key}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{key}={value}")
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".server.properties.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write("\n".join(out) + "\n")
        try:
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        except FileNotFoundError:
            pass  # a new file keeps mkstemp's owner-only mode
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


async def api_world_rename(request: web.Request) -> web.Response:
    """Rename the ACTIVE world to a name a person said (`{"name": "Our
    World"}`): the folder gets a safe form of it and the MOTD the name as
    said. brAIn's `minecraft_world(rename)` reaches this through the
    integration's `rename_world` service."""
    body = await _json_body(request)
    name = str(body.get("name") or "").replace("\n", " ").strip()[:60]
    folder = world_folder_name(name)
    if not folder:
        return web.json_response({"error": "Give the world a name with at least one letter "
                                           "or digit."}, status=400)
    rc, active = await _run_world_manager("active")
    active = active.strip()
    if rc != 0 or not VALID_WORLD_NAME.match(active):
        return web.json_response({"error": "Could not tell which world is active."}, status=500)
    if folder == active:
        await asyncio.to_thread(_set_property_in, _under(MC_WORLDS_DIR, active,
                                                         "server.properties"), "motd", name)
        return web.json_response({"ok": True, "folder": active, "display_name": name,
                                  "message": f"The world is already '{active}'; its name in the "
                                             f"server list is now '{name}' (shown after the "
                                             "next restart)."})
    return await _rename_world(active, folder, display=name)


async def _persist_option(option_key: str, value) -> str | None:
    """Write a single add-on option (e.g. memory_mb) via the Supervisor API.
    Returns None on success or a short error string.

    Supervisor's POST /addons/self/options REPLACES the entire options object
    and validates it against the schema, so we must GET the current options,
    merge our key in, and POST the merged object — otherwise every other
    required field reads as "missing" and the call is rejected."""
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        return "SUPERVISOR_TOKEN not set"
    base = os.environ.get("SUPERVISOR_API_URL", "http://supervisor")
    import aiohttp
    try:
        timeout = aiohttp.ClientTimeout(total=8)
        headers = {"Authorization": f"Bearer {token}"}
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{base}/addons/self/info", headers=headers) as resp:
                if resp.status != 200:
                    return f"info HTTP {resp.status}"
                info = await resp.json()
            options = (info.get("data") or {}).get("options") or {}
            options[option_key] = value
            async with session.post(
                f"{base}/addons/self/options",
                headers=headers,
                json={"options": options},
            ) as resp:
                if resp.status == 200:
                    return None
                body = (await resp.text())[:200]
                return f"Supervisor HTTP {resp.status}: {body}"
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


async def _addon_options() -> dict:
    """The add-on's options as the Supervisor has them now; {} without an answer."""
    import aiohttp
    base = os.environ.get("SUPERVISOR_API_URL", "http://supervisor")
    headers = {"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.get(f"{base}/addons/self/info", headers=headers) as resp:
                info = await resp.json() if resp.status == 200 else {}
        return (info.get("data") or {}).get("options") or {}
    except Exception:  # noqa: BLE001
        return {}


# What a featured world's switch wrote over: {option: {"was": …, "pinned": …}}.
# The options are the app's, not the world's, so the next world of one's own
# would start on the featured world's old Minecraft version.
PINNED_OPTIONS = "featured-world-options.json"


async def _remember_pinned(pins: dict) -> None:
    now = await _addon_options()
    path = MC_PANEL_STATE / PINNED_OPTIONS
    kept = _read_json(path, {})
    # From one featured world to another, "was" is what it was before the first.
    rows = {**kept, **{k: {"was": kept[k]["was"] if k in kept and kept[k]["pinned"] == now[k]
                           else now[k], "pinned": v}
                       for k, v in pins.items() if k in now}}
    try:
        path.write_text(json.dumps(rows))
    except OSError as exc:
        logging.warning("could not record the options from before the featured world: %s", exc)


async def _put_back_pinned() -> dict[str, object]:
    """Undo a featured world's pins; what was put back. An option somebody has
    changed since is theirs and stays."""
    path = MC_PANEL_STATE / PINNED_OPTIONS
    rows = _read_json(path, {})
    if not rows:
        return {}
    now = await _addon_options()
    if not now:
        return {}
    done: dict[str, object] = {}
    failed = False
    for key, row in rows.items():
        if now.get(key) == row["pinned"] and row["was"] != row["pinned"]:
            if await _persist_option(key, row["was"]):
                failed = True
            else:
                done[key] = row["was"]
    if not failed:
        path.unlink(missing_ok=True)
    return done


async def _supervisor_restart_self() -> str | None:
    """Ask the Supervisor to restart this add-on. Returns None on success
    or a short error string on failure. Fire-and-forget: the Supervisor
    queues the restart and responds immediately."""
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        return "SUPERVISOR_TOKEN not set"
    base = os.environ.get("SUPERVISOR_API_URL", "http://supervisor")
    # aiohttp is already imported at module scope (from aiohttp import web);
    # we use the client session from the same package here.
    import aiohttp
    try:
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                f"{base}/addons/self/restart",
                headers={"Authorization": f"Bearer {token}"},
            ) as resp:
                if resp.status == 200:
                    return None
                body = (await resp.text())[:200]
                return f"Supervisor HTTP {resp.status}: {body}"
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


async def api_worlds_delete(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    if not VALID_WORLD_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    rc, out = await _run_world_manager("delete", name)
    if rc != 0:
        status = 409 if "active profile" in out else 400
        return web.json_response({"error": out.strip()}, status=status)
    return web.json_response({"ok": True})


# Keys of server.properties that belong to this server and not to the world:
# the RCON password and the other secrets, and the addresses it listens on.
_SERVER_KEYS = re.compile(r"^(rcon\.|query\.|management-server-|server-(ip|port)\s*=)")


def _build_world_zip(world_dir: Path, out_path: Path) -> bool:
    """Build a streaming-friendly zip of the world's save dirs into out_path.

    The world, its nether and its end under the names they have here, and
    server.properties without this server's own keys. plugins/, mods/ and the
    backups are left out: they are the install's, not the world's, and
    backups are enormous. False when there is no world in the folder.

    Runs in a thread (asyncio.to_thread). Uses ZIP_DEFLATED with a low
    compression level — Minecraft worlds are mostly already-compressed
    .mca region files, so heavy compression wastes CPU for ~1% gain."""
    props = world_dir / "server.properties"
    lines = props.read_text().splitlines() if props.is_file() else []
    named = next((ln.partition("=")[2] for ln in lines if ln.startswith("level-name=")), "")
    level = _safe_level_name(_unescape_java_property(named))
    if not (world_dir / level / "level.dat").is_file():
        return False
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        for suffix in _DIMENSIONS:
            sub = world_dir / (level + suffix)
            if not sub.is_dir():
                continue
            for entry in sub.rglob("*"):
                if entry.is_file():
                    zf.write(entry, entry.relative_to(world_dir))
        # server.properties lets the receiver pick up gamemode / difficulty /
        # seed without having to ask.
        zf.writestr("server.properties", "".join(
            ln + "\n" for ln in lines if not _SERVER_KEYS.match(ln)))
    return True


async def api_worlds_export(request: web.Request) -> web.StreamResponse:
    """Stream the named world's save data back as a `.zip` for sharing or
    off-host backup. The active world is safe to download too — the JVM
    keeps writing during the export, but the zip is built from a
    point-in-time read of region files which Minecraft tolerates well
    enough for sharing purposes. For consistent backups use the Backups
    tab instead (RCON save-all flush + git/tar snapshot)."""
    name = request.match_info["name"]
    if not VALID_WORLD_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    world_dir = _under(MC_WORLDS_DIR, name)
    if not world_dir.is_dir():
        return web.json_response({"error": "world not found"}, status=404)

    # Build the zip in a temp file we own so we can stream + cleanup. We
    # put it under MC_PANEL_STATE/exports rather than /tmp because /tmp on
    # many HA hosts is tmpfs and a multi-GB world would OOM the box.
    out_dir = MC_PANEL_STATE / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Best-effort: purge any leftover exports older than an hour. If a
    # previous request was killed mid-stream the temp file lingers; this
    # keeps the directory from accumulating gigabytes over time.
    cutoff = time.time() - 3600
    for stale in out_dir.glob("*.zip"):
        try:
            if stale.stat().st_mtime < cutoff:
                stale.unlink()
        except OSError:
            # One stale export that will not delete is retried on the next export.
            pass

    handle = tempfile.NamedTemporaryFile(delete=False, dir=out_dir, suffix=".zip")
    out_path = Path(handle.name)
    handle.close()
    try:
        if world_dir == MC_SERVER_DIR.resolve():
            # What was built in the last minutes is in the server's memory.
            await asyncio.to_thread(save_world)
        if not await asyncio.to_thread(_build_world_zip, world_dir, out_path):
            return web.json_response(
                {"error": f"'{name}' has no world to download yet. Switch to it once so "
                          "that the server makes it."}, status=409)
        size = out_path.stat().st_size
        ts = time.strftime("%Y-%m-%d")
        resp = web.StreamResponse(status=200, headers={
            "Content-Type": "application/zip",
            "Content-Length": str(size),
            "Content-Disposition": f'attachment; filename="{name}-{ts}.zip"',
            "Cache-Control": "no-store",
        })
        await resp.prepare(request)
        with open(out_path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                await resp.write(chunk)
        await resp.write_eof()
        return resp
    finally:
        out_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Routes: API — resource-pack hosting
# ---------------------------------------------------------------------------
# Packs are stored at /config/resource-packs/ (global; shared across worlds)
# and exposed publicly at GET /pack/<filename> on the same port the panel
# binds — host_network: true means that port is directly reachable on the
# LAN, which is what Minecraft clients need to fetch the pack on join.
VALID_PACK_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}\.zip$")
MAX_PACK_SIZE = 250 * 1024 * 1024  # 250 MB — Mojang's own client cap


def _pack_sha1(path: Path) -> str:
    h = hashlib.sha1()  # noqa: S324 — Minecraft requires SHA-1 for resource-pack-sha1
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


async def api_resource_packs_list(_: web.Request) -> web.Response:
    MC_RESOURCE_PACKS.mkdir(parents=True, exist_ok=True)
    packs = []
    for p in sorted(MC_RESOURCE_PACKS.glob("*.zip")):
        stat = p.stat()
        packs.append({
            "name": p.name,
            "size": stat.st_size,
            "mtime": int(stat.st_mtime),
            "sha1": _pack_sha1(p),
        })
    return web.json_response({"packs": packs})


async def api_resource_pack_upload(request: web.Request) -> web.Response:
    """Stream a multipart upload to /config/resource-packs/<name>.zip and
    return its SHA-1 so the user can copy it (or use the apply endpoint to
    write it to the active world automatically)."""
    MC_RESOURCE_PACKS.mkdir(parents=True, exist_ok=True)
    reader = await request.multipart()
    name = None
    saved: Path | None = None
    total = 0
    async for part in reader:
        if part.name == "name":
            name = (await part.text()).strip()
        elif part.name == "file":
            # Use the form's "name" if provided, otherwise fall back to the
            # uploaded filename. Validate either way.
            target_name = name or (part.filename or "").strip()
            if not VALID_PACK_NAME.match(target_name or ""):
                return web.json_response(
                    {"error": "name must end in .zip and contain only A-Z a-z 0-9 . _ -"},
                    status=400,
                )
            saved = _under(MC_RESOURCE_PACKS, target_name)
            tmp = saved.with_suffix(saved.suffix + ".uploading")
            with open(tmp, "wb") as f:
                while True:
                    chunk = await part.read_chunk(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_PACK_SIZE:
                        f.close()
                        tmp.unlink(missing_ok=True)
                        return web.json_response(
                            {"error": f"upload exceeds {MAX_PACK_SIZE // (1024*1024)} MB limit"},
                            status=413,
                        )
                    f.write(chunk)
            tmp.replace(saved)
    if saved is None:
        return web.json_response({"error": "no file uploaded"}, status=400)
    return web.json_response({
        "ok": True,
        "name": saved.name,
        "size": saved.stat().st_size,
        "sha1": _pack_sha1(saved),
    })


async def api_resource_pack_delete(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    if not VALID_PACK_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    target = _under(MC_RESOURCE_PACKS, name)
    if not target.is_file():
        return web.json_response({"error": "not found"}, status=404)
    try:
        if request.query.get("force") != "1":
            addons.refuse_shared(_addon_context(), "resourcepack", name)
    except addons.AddonError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    target.unlink()
    return web.json_response({"ok": True})


def _write_properties(props: dict[str, str], note: str) -> None:
    lines = [
        "# server.properties — active world is the source of truth.",
        f"# {note}: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
    ]
    lines.extend(_property_line(k, v) for k, v in sorted(props.items()))
    # A scratch name of its own, never `server.properties.tmp`: two writers
    # sharing one scratch name lose one write silently (brAIn's atomic_write
    # bullet), and the add-on browser and this tab can both write here.
    fd, tmp = tempfile.mkstemp(dir=str(MC_SERVER_DIR), prefix=".server.properties.",
                               suffix=".tmp")
    target = MC_SERVER_DIR / "server.properties"
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        # The file keeps the mode it had: mkstemp creates 0600, and a mode
        # invented here is a second answer to who may read it. The panel and
        # the JVM run as the same `minecraft` user, so a brand-new file at
        # 0600 is one the server can still read.
        try:
            os.chmod(tmp, target.stat().st_mode & 0o7777)
        except FileNotFoundError:
            pass  # no file yet: mkstemp's owner-only mode is the right default
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _apply_resource_pack(pack: Path, host: str, port) -> tuple[str, str]:
    """Point the active world's server.properties at a pack; its URL and SHA-1."""
    sha1 = _pack_sha1(pack)
    url = f"http://{host}:{port}/pack/{pack.name}"
    props = _read_properties()
    props["resource-pack"] = url
    props["resource-pack-sha1"] = sha1
    _write_properties(props, "Resource pack staged via panel")
    return url, sha1


async def api_resource_pack_apply(request: web.Request) -> web.Response:
    """Write the pack's URL + SHA-1 into the active world's server.properties.
    The URL is built from this machine's LAN address, so nobody has to work out
    where Minecraft clients reach this add-on.
    """
    name = request.match_info["name"]
    if not VALID_PACK_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    pack = _under(MC_RESOURCE_PACKS, name)
    if not pack.is_file():
        return web.json_response({"error": "not found"}, status=404)
    # Never the request's Host: through ingress that is the name the browser
    # opened Home Assistant by, which can be a Nabu Casa address.
    body = await request.json() if await request.read() else {}
    host = str(body.get("host") or _lan_address()).split(":", 1)[0]
    url, sha1 = _apply_resource_pack(pack, host, body.get("port") or 8099)
    _note_change("switched to", "resourcepack", addons._title_from_file(name))
    return web.json_response({"ok": True, "url": url, "sha1": sha1})


# ---------------------------------------------------------------------------
# Routes: API — the add-on browser (Modrinth, server-side content only)
# ---------------------------------------------------------------------------
def _geyser_packs() -> Path:
    """Where Geyser takes Bedrock packs from."""
    home = "config/Geyser-Fabric" if _server_type() == "fabric" else "plugins/Geyser-Spigot"
    return MC_SERVER_DIR / home / "packs"


CONVERTER = SCRIPTS_DIR / "convert-java-pack-to-bedrock.py"


def _server_type() -> str:
    meta = _read_json(MC_SERVER_DIR / ".server-meta.json", {})
    if meta.get("server_type"):
        return str(meta["server_type"]).lower()
    try:
        with open(os.environ.get("MC_OPTIONS_FILE", "/data/options.json")) as f:
            return str(json.load(f).get("server_type") or "paper").lower()
    except (OSError, ValueError):
        return "paper"


def _addon_context() -> addons.Context:
    return addons.Context(
        server_type=_server_type(),
        version=addons.game_version(_read_json(MC_SERVER_DIR / ".server-meta.json", {}),
                                    _read_json(MC_PANEL_STATE / "stats.json", {})),
        server_dir=MC_SERVER_DIR,
        level_name=_read_properties().get("level-name", "world") or "world",
        packs_dir=MC_RESOURCE_PACKS,
        worlds_dir=MC_WORLDS_DIR,
    )


def _lan_address() -> str:
    """This host's address on the LAN, which is what a player's client fetches
    a resource pack from. Asked of the routing table (a UDP socket that
    sends nothing), because the request that installed the pack may have come
    over loopback — from Home Assistant or brAIn — and `127.0.0.1` is the
    one address no player can reach."""
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))  # TEST-NET-1: routed, never sent to
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _modrinth_session():
    import aiohttp
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120))


def _server_launch() -> tuple[bool, float | None]:
    """Whether the server is running, and when it was launched.

    server-launcher.sh writes launcher.pid immediately before it starts the
    JVM and removes it when the JVM exits, so the file's mtime is the launch:
    a jar newer than it is one the running server has not loaded.
    """
    pid_file = MC_PANEL_STATE / "launcher.pid"
    try:
        pid = int(pid_file.read_text().strip())
        os.kill(pid, 0)
        return True, pid_file.stat().st_mtime
    except (OSError, ValueError):
        return False, None


ADDON_CHANGES = "addon-changes.json"
# Kinds a running server only picks up on a restart. A data pack is not one:
# the panel reloads data packs live.
RESTART_KINDS = ("plugin", "mod", "resourcepack")


def _addon_changes() -> list[dict]:
    """What the panel changed since the server launched and still needs a restart.

    Anything older than the launch has been picked up and is dropped; with
    the server stopped there is nothing to restart, so nothing is pending.
    """
    running, started = _server_launch()
    rows = _read_json(MC_PANEL_STATE / ADDON_CHANGES, [])
    if not isinstance(rows, list) or not running:
        return []
    return [r for r in rows if isinstance(r, dict) and float(r.get("at") or 0) > (started or 0)]


def _note_change(action: str, kind: str, title: str) -> None:
    """Record a change the running server will only see after a restart."""
    if kind not in RESTART_KINDS:
        return
    running, _ = _server_launch()
    if not running:
        return
    rows = _addon_changes()
    rows = [r for r in rows if not (r.get("title") == title and r.get("kind") == kind)]
    rows.append({"action": action, "kind": kind, "title": title, "at": time.time()})
    path = MC_PANEL_STATE / ADDON_CHANGES
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".addon-changes.", suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(rows[-100:], fh)
        os.replace(tmp, path)
    except OSError:
        pass  # a missing note costs a line in a banner, never the install


def _active_pack() -> str:
    url = _read_properties().get("resource-pack", "")
    return url.rsplit("/pack/", 1)[1] if "/pack/" in url else ""


# What the add-on list has to ask for rather than read (addon_facts.py). The
# tab asks for the list every five seconds, so the server is asked and its log
# read on at most every FACTS_S, and plugin data is measured, in the
# background, at most every DATA_SIZES_S: a map plugin's is many thousands of
# files.
FACTS_S = 20
DATA_SIZES_S = 900
_ADDON_FACTS: dict = {"at": 0.0, "asked": 0, "packs_off": set(), "log": None,
                      "data": {}, "data_at": 0.0, "task": None, "data_task": None}


async def _look_up_addon_facts(ctx: addons.Context) -> None:
    facts = _ADDON_FACTS
    facts["asked"] += 1
    asked = facts["asked"]
    reply = None
    if _server_launch()[0]:
        try:
            reply = await _rcon_command("minecraft:datapack list enabled")
        except Exception:  # noqa: BLE001 — starting, or not answering: the save says
            reply = None
    if facts["log"] is None:
        facts["log"] = addon_facts.LogComplaints(MC_CONSOLE_LOG)
    off, _ = await asyncio.gather(
        asyncio.to_thread(
            addon_facts.packs_off,
            addons.destination("datapack", ctx.server_dir, ctx.level_name, ctx.packs_dir),
            ctx.server_dir / ctx.level_name / "level.dat", reply, mcmap.read_nbt_file),
        asyncio.to_thread(facts["log"].read, _server_launch()[1]))
    if facts["asked"] == asked:  # else the packs were reloaded meanwhile
        facts.update(at=time.time(), packs_off=off)


async def _measure_plugin_data(ctx: addons.Context) -> None:
    level = ctx.level_name
    _ADDON_FACTS["data"] = await asyncio.to_thread(
        addon_facts.data_sizes, ctx.server_dir,
        {level, level + "_nether", level + "_the_end"}, addons._ident)
    _ADDON_FACTS["data_at"] = time.time()


async def _addon_facts(ctx: addons.Context) -> None:
    """Bring _ADDON_FACTS up to date, without keeping the list waiting for a
    server that is slow to answer: the next one has it."""
    facts = _ADDON_FACTS
    task = facts["task"]
    if (task is None or task.done()) and time.time() - facts["at"] > FACTS_S:
        task = facts["task"] = asyncio.create_task(_look_up_addon_facts(ctx))
    if task is not None and not task.done():
        await asyncio.wait({task}, timeout=2)
    data = facts["data_task"]
    if (data is None or data.done()) and time.time() - facts["data_at"] > DATA_SIZES_S:
        facts["data_task"] = asyncio.create_task(_measure_plugin_data(ctx))


async def _reload_packs() -> bool:
    """Have the running server read this world's data packs again; False when
    it is not there to ask."""
    try:
        await _rcon_command("minecraft:reload")
        return True
    except Exception:  # noqa: BLE001 — stopped, or still starting
        return False
    finally:
        _ADDON_FACTS["asked"] += 1
        _ADDON_FACTS["at"] = 0.0


async def _enable_pack(ctx: addons.Context, name: str) -> str:
    """Switch on a data pack that is in its folder but that the world keeps
    switched off; what to tell the person when it stays off, "" when it is on."""
    await _look_up_addon_facts(ctx)
    if name not in _ADDON_FACTS["packs_off"]:
        return ""
    quoted = name.replace("\\", "\\\\").replace('"', '\\"')
    try:
        said = await _rcon_command(f'minecraft:datapack enable "file/{quoted}"')
    except Exception:  # noqa: BLE001
        return ("This world has it turned off, and only the running server can turn it on. "
                "Start the server, then turn it on.")
    await _look_up_addon_facts(ctx)
    if name not in _ADDON_FACTS["packs_off"]:
        return ""
    return f"The server did not turn it on. {said.strip()}".strip()


def _world_contents(ctx: addons.Context) -> dict:
    running, started = _server_launch()
    # Who made each data pack, from the records: the scripts written through
    # Home Assistant, and the packs this add-on ships (the companion's).
    origins = addons.datapack_origins(
        ctx, worldscripts.pack_origins(ctx.server_dir, ctx.level_name),
        spyglass.PACK_SOURCE.parent)
    return addons.world_contents(ctx, running=running, started_at=started,
                                 active_pack=_active_pack(), changes=_addon_changes(),
                                 origins=origins, facts=_ADDON_FACTS)


async def api_addons(_: web.Request) -> web.Response:
    ctx = _addon_context()
    await _addon_facts(ctx)
    kinds = addons.kinds_for(ctx.server_type)
    return web.json_response({
        "server_type": ctx.server_type,
        "game_version": ctx.version,
        # The active world's name as the Worlds tab shows it, for the tab's
        # first line.
        "world_name": os.environ.get("ACTIVE_WORLD", "").strip() or ctx.level_name,
        "kinds": [{"kind": k, "label": addons.KIND_LABELS[k], "reach": addons.REACH[k]}
                  for k in kinds],
        "installed": addons.installed(ctx),
        "world": _world_contents(ctx),
        "players_online": int(_read_json(MC_PANEL_STATE / "stats.json", {}).get("online") or 0),
        "bedrock_ready": addons.bedrock_ready(ctx.server_dir, ctx.server_type),
    })


def _options() -> dict:
    try:
        with open(os.environ.get("MC_OPTIONS_FILE", "/data/options.json")) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# One check an hour is plenty: a new Paper build is a daily event at most,
# and the tab polls the world list every few seconds.
SOFTWARE_CHECK_S = 3600
_SOFTWARE_CHECK: dict = {"at": 0.0, "key": "", "result": None}


async def _software_payload(force: bool = False) -> dict:
    meta = _read_json(MC_SERVER_DIR / ".server-meta.json", {})
    opts = _options()
    server_type = str(meta.get("server_type") or opts.get("server_type") or "paper").lower()
    current = str(meta.get("version") or "")
    key = f"{server_type}:{current}"
    check = _SOFTWARE_CHECK
    if force or check["key"] != key or time.time() - check["at"] > SOFTWARE_CHECK_S:
        try:
            async with _modrinth_session() as session:
                result = await addons.newest_server(session, server_type, current)
            result["error"] = ""
        except Exception as exc:  # noqa: BLE001 — offline, a shape change
            result = {"checked": False, "newest_version": "", "newest_build": "",
                      "error": f"Could not check for updates ({type(exc).__name__})."}
        check.update(at=time.time(), key=key, result=result)
    result = dict(check["result"] or {})
    newest = result.get("newest_version") or ""
    upgrade = bool(addons.RELEASE_RE.match(newest) and addons.RELEASE_RE.match(current or "")
                   and addons.version_key(newest) > addons.version_key(current))
    build = str(meta.get("build") or "")
    newer_build = bool(result.get("newest_build") and build.isdigit()
                       and result["newest_build"].isdigit()
                       and int(result["newest_build"]) > int(build))
    pending = ""
    try:
        pending = (MC_SERVER_DIR / ".upgrade-to").read_text().strip()
    except OSError:
        pending = ""  # no upgrade has been asked for
    return {
        "server_type": server_type,
        "version": current,
        "build": build,
        "version_option": str(opts.get("minecraft_version") or "LATEST"),
        "auto_update": opts.get("auto_update_server", True) is not False,
        "bedrock_support": opts.get("enable_bedrock_support", True) is not False,
        "newest_version": newest,
        "newest_build": result.get("newest_build") or "",
        "upgrade_available": upgrade,
        "build_update_available": newer_build,
        "upgrade_pending": pending,
        "checked": bool(result.get("checked")),
        "check_error": result.get("error") or "",
        "checked_at": int(check["at"]),
        "bedrock_ready": addons.bedrock_ready(MC_SERVER_DIR, server_type),
        "components": addons.components(MC_SERVER_DIR),
    }


async def api_server_software(request: web.Request) -> web.Response:
    return web.json_response(await _software_payload(force=request.query.get("refresh") == "1"))


async def api_server_software_update(request: web.Request) -> web.Response:
    """Fetch the newest of everything, or move this world to a newer Minecraft.

    Both are an add-on restart: that is when the server jar, Geyser,
    Floodgate and ViaVersion are downloaded (a server restart relaunches
    Java, and fetches only a Geyser or Floodgate that is missing). An upgrade
    is also a one-way change to the world, so it takes a backup first and
    refuses if the backup fails.
    """
    try:
        body = await request.json()
    except ValueError:
        body = {}
    target = str(body.get("upgrade_to") or "").strip()
    soft = await _software_payload()
    notes = []
    if target:
        if not soft["upgrade_available"] or target != soft["newest_version"]:
            return web.json_response(
                {"error": f"Minecraft {target} is not the upgrade on offer for this world."},
                status=409)
        proc = await asyncio.create_subprocess_exec(
            str(SCRIPTS_DIR / "backup.sh"),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, "BACKUP_KIND": "before a world change"})
        out_b, _ = await proc.communicate()
        if proc.returncode != 0:
            tail = out_b.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            return web.json_response(
                {"error": f"The backup did not finish, so nothing was upgraded. {tail[0]}"},
                status=409)
        notes.append("A backup was taken first — the Backups tab has it.")
        if soft["version_option"].upper() == "LATEST":
            (MC_SERVER_DIR / ".upgrade-to").write_text(target + "\n")
        else:
            err = await _persist_option("minecraft_version", target)
            if err:
                return web.json_response(
                    {"error": f"Could not change the version setting: {err}"}, status=502)
    elif not soft["auto_update"]:
        notes.append("auto_update_server is off in Configuration, so the server itself "
                     "keeps its build; the plugins under it still update.")
    err = await _supervisor_restart_self()
    if err:
        return web.json_response({"error": f"The add-on did not restart: {err}"}, status=502)
    return web.json_response({"ok": True, "notes": notes})


async def api_addons_remove_file(request: web.Request) -> web.Response:
    """Take anything out of this world — browser-added or not.

    What the browser added goes through `addons.remove`, so a library that
    something still needs is refused and the record is kept true. Anything
    else is a file in one of four folders, named by the list this screen
    showed; bundled crossplay plugins are never removable from here.
    """
    try:
        body = await request.json()
    except ValueError:
        body = {}
    kind = str(body.get("kind") or "")
    name = os.path.basename(str(body.get("file") or ""))
    ctx = _addon_context()
    if addons._bundled(kind, name):
        return web.json_response(
            {"error": "That plugin is what lets Bedrock, iPad and console players join, "
                      "so it is not removed from here."}, status=409)
    row = next((it for it in _world_contents(ctx)["items"]
                if it["kind"] == kind and it["file"] == name), None)
    if row is None:
        return web.json_response({"error": "That is not in this world any more."}, status=404)
    if row.get("keep_why"):
        return web.json_response({"error": row["keep_why"]}, status=409)
    # From here on the name is the one the world's own listing holds, never
    # the request's: the request only chose which row.
    name = row["file"]
    if row["id"]:
        try:
            addons.remove(ctx, row["id"], force=bool(body.get("force")))
        except addons.AddonError as exc:
            return web.json_response({"error": str(exc)}, status=409)
    else:
        try:
            addons.remove_manual(ctx, kind, name, force=bool(body.get("force")))
        except addons.AddonError as exc:
            return web.json_response({"error": str(exc)}, status=409)
        if row.get("source") == "scripts":
            # The scripts' record follows the pack it was in out of the world.
            worldscripts.forget_pack(ctx.server_dir, ctx.level_name,
                                     addons._on_name(kind, name))
    if kind == "resourcepack" and name == _active_pack():
        props = _read_properties()
        props["resource-pack"] = ""
        props["resource-pack-sha1"] = ""
        _write_properties(props, "Resource pack removed via add-ons")
        _under(_geyser_packs(), Path(name).stem + ".mcpack").unlink(missing_ok=True)
    if kind == "datapack":
        await _reload_packs()
    elif row["status"] != "unused":
        _note_change("removed", kind, row["title"])
    return web.json_response({"ok": True, "removed": row["title"],
                              "world": _world_contents(_addon_context())})


async def api_addons_turn(request: web.Request) -> web.Response:
    """Turn one plugin, mod or data pack in this world off, or on again;
    nothing is deleted.

    The row is chosen from this world's own listing, as for a removal. A
    plugin or mod changes when the server next starts; a data pack at once,
    because the server reloads its data packs.
    """
    try:
        body = await request.json()
    except ValueError:
        body = {}
    kind = str(body.get("kind") or "")
    name = os.path.basename(str(body.get("file") or ""))
    on = body.get("on") is True
    ctx = _addon_context()
    row = next((it for it in _world_contents(ctx)["items"]
                if it["kind"] == kind and it["file"] == name), None)
    if row is None:
        return web.json_response({"error": "That is not in this world any more."}, status=404)
    if not on and not row.get("can_turn_off"):
        return web.json_response(
            {"error": row.get("keep_why") or "That one cannot be turned off here."}, status=409)
    if not (on and row.get("off_in_world")):
        try:
            addons.set_enabled(ctx, kind, row["file"], on)
        except addons.AddonError as exc:
            return web.json_response({"error": str(exc)}, status=409)
    if kind == "datapack":
        # A stopped server reads the folder when it starts.
        await _reload_packs()
        refused = await _enable_pack(ctx, addons._on_name(kind, row["file"])) if on else ""
        if refused:
            return web.json_response({"error": refused}, status=409)
    else:
        _note_change("turned on" if on else "turned off", kind, row["title"])
    return web.json_response({"ok": True, "title": row["title"], "on": on,
                              "world": _world_contents(_addon_context())})


async def api_addons_use_pack(request: web.Request) -> web.Response:
    """Make a resource pack in the library the one this world offers."""
    try:
        body = await request.json()
    except ValueError:
        body = {}
    name = os.path.basename(str(body.get("file") or ""))
    if not VALID_PACK_NAME.match(name):
        return web.json_response({"error": "invalid name"}, status=400)
    pack = _under(MC_RESOURCE_PACKS, name)
    if not pack.is_file():
        return web.json_response({"error": "That pack is not in the library."}, status=404)
    # The LAN address, never the request's Host: through ingress that is the
    # Supervisor's internal address, which no player's game can reach.
    _apply_resource_pack(pack, _lan_address(), 8099)
    _note_change("switched to", "resourcepack", addons._title_from_file(name))
    return web.json_response({"ok": True, "world": _world_contents(_addon_context())})


async def api_addons_search(request: web.Request) -> web.Response:
    ctx = _addon_context()
    kind = request.query.get("kind") or "all"
    try:
        offset = int(request.query.get("offset") or 0)
    except ValueError:
        offset = 0
    try:
        async with _modrinth_session() as session:
            client = addons.Modrinth(session)
            if kind == "all":
                result = await addons.search_all(client, ctx, request.query.get("q", ""), offset)
            else:
                result = await addons.search(client, ctx, kind, request.query.get("q", ""), offset)
    except addons.AddonError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except Exception as exc:  # noqa: BLE001 — offline, DNS, a timeout
        return web.json_response(
            {"error": f"Modrinth could not be reached ({type(exc).__name__})."}, status=502)
    return web.json_response(result)


RESTART_NOTE = "Restart the server for it to load."


async def _after_install(kind: str, rows: list[dict], ctx: addons.Context) -> dict:
    """What an install still needs: a reload, a restart, a pack pointed at."""
    notes: list[str] = []
    restart = kind in ("plugin", "mod")
    if kind == "datapack":
        notes.append("Data packs reloaded — it is live for everyone now."
                     if await _reload_packs() else
                     "It takes effect the next time the server starts.")
    if (kind == "resourcepack" and rows and rows[-1].get("required_by")
            and _active_pack() not in ("", rows[-1]["file"])):
        # It came along with something else, and a world offers one pack.
        notes.append(f"{rows[-1]['required_by']} needs the resource pack {rows[-1]['title']}, and "
                     f"this world offers another one. Select 'Use in this world' on "
                     f"{rows[-1]['title']} to offer it instead.")
    elif kind == "resourcepack" and rows:
        pack = _under(MC_RESOURCE_PACKS, rows[-1]["file"])
        url, _ = _apply_resource_pack(pack, _lan_address(), 8099)
        notes.append(f"Java players are offered it on join, from {url}.")
        restart = True
        geyser = _geyser_packs()
        if geyser.parent.is_dir():
            geyser.mkdir(parents=True, exist_ok=True)
            out = geyser / (Path(pack.name).stem + ".mcpack")
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(CONVERTER), str(pack), str(out), rows[-1]["title"],
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            await proc.communicate()
            notes.append("The Bedrock conversion failed, so Bedrock players will see "
                         "default textures." if proc.returncode else
                         "Bedrock and iPad players get a converted copy through Geyser."
                         if addons.bedrock_ready(ctx.server_dir, ctx.server_type) else
                         "A converted copy is kept for tablets, phones and consoles, which "
                         "cannot join this world as it is now.")
        else:
            notes.append("Geyser is not installed, so Bedrock players are not sent it.")
    if restart:
        notes.append(RESTART_NOTE)
    return {"restart_needed": restart, "notes": notes}


async def _after_installs(rows: list[dict], ctx: addons.Context) -> dict:
    """The same for everything one press wrote, each row by its own kind."""
    by_kind: dict[str, list[dict]] = {}
    for row in rows:
        by_kind.setdefault(row["kind"], []).append(row)
    notes: list[str] = []
    restart = False
    for kind, group in by_kind.items():
        after = await _after_install(kind, group, ctx)
        for row in group:
            _note_change("added", kind, row["title"])
        restart = restart or after["restart_needed"]
        notes += [n for n in after["notes"] if n != RESTART_NOTE]
    if restart:
        notes.append(RESTART_NOTE)
    return {"restart_needed": restart, "notes": notes}


async def api_addons_install(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        body = {}
    ctx = _addon_context()
    if isinstance(body, dict) and "items" in body:
        return await _install_batch(body.get("items"), ctx)
    project_id = str(body.get("id") or "").strip()
    kind = str(body.get("kind") or "").strip()
    try:
        async with _modrinth_session() as session:
            rows = await addons.install(addons.Modrinth(session), ctx, project_id, kind)
    except addons.AddonError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except Exception as exc:  # noqa: BLE001
        return web.json_response(
            {"error": f"The install did not finish ({type(exc).__name__}: {exc})."}, status=502)
    after = await _after_installs(rows, ctx)
    return web.json_response({"ok": True, "installed": rows, **after,
                              "world": _world_contents(_addon_context())})


async def _install_batch(items, ctx: addons.Context) -> web.Response:
    """Several add-ons in one press: one reload, one restart, one answer."""
    try:
        async with _modrinth_session() as session:
            results = await addons.install_many(addons.Modrinth(session), ctx, items)
    except addons.AddonError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except Exception as exc:  # noqa: BLE001
        return web.json_response(
            {"error": f"The install did not finish ({type(exc).__name__}: {exc})."}, status=502)
    after = await _after_installs([row for res in results if res.get("ok")
                                   for row in res["installed"]], ctx)
    return web.json_response({"ok": any(r.get("ok") for r in results), "results": results, **after,
                              "world": _world_contents(_addon_context())})


_ADDON_UPDATES: dict = {"key": None, "at": 0.0, "result": None}
ADDON_UPDATES_TTL = 300


async def api_addons_updates(_: web.Request) -> web.Response:
    """Whether each browser-added add-on has a newer build on Modrinth.

    Asked by the panel when the Add-ons pane opens, never on a timer: one
    Modrinth `versions` call per add-on, remembered for a few minutes and
    forgotten as soon as the world's record or the server's version changes
    (an Update just ran, a world was switched).
    """
    ctx = _addon_context()
    manifest = addons.read_manifest(ctx.server_dir)
    key = (str(ctx.server_dir), ctx.server_type, ctx.version,
           tuple(sorted((pid, str(r.get("version_id") or r.get("version") or ""))
                        for pid, r in manifest.items())))
    cached = _ADDON_UPDATES
    if cached["key"] == key and time.time() - cached["at"] < ADDON_UPDATES_TTL:
        return web.json_response({"updates": cached["result"]})
    try:
        async with _modrinth_session() as session:
            result = await addons.check_updates(addons.Modrinth(session), ctx)
    except Exception as exc:  # noqa: BLE001 — offline, DNS, a timeout
        return web.json_response(
            {"error": f"Modrinth could not be reached ({type(exc).__name__})."}, status=502)
    if not any(v.get("state") == "unknown" for v in result.values()):
        _ADDON_UPDATES.update(key=key, at=time.time(), result=result)
    return web.json_response({"updates": result})


async def api_addons_remove(request: web.Request) -> web.Response:
    ctx = _addon_context()
    project_id = request.match_info["id"]
    # What the add-on keeps in the world is kept whichever call asks.
    kept = next((it["keep_why"] for it in _world_contents(ctx)["items"]
                 if it["keep_why"] and project_id in (it["key"], it["file"])), "")
    if kept:
        return web.json_response({"error": kept}, status=409)
    try:
        row = addons.remove(ctx, project_id, force=request.query.get("force") == "1")
    except addons.AddonError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    notes = []
    if row["kind"] == "resourcepack":
        props = _read_properties()
        if props.get("resource-pack", "").endswith("/pack/" + row["file"]):
            props["resource-pack"] = ""
            props["resource-pack-sha1"] = ""
            _write_properties(props, "Resource pack removed via add-on browser")
            notes.append("It is no longer offered to players.")
        mcpack = _geyser_packs() / (Path(row["file"]).stem + ".mcpack")
        mcpack.unlink(missing_ok=True)
    if row["kind"] == "datapack":
        await _reload_packs()
    else:
        notes.append("Restart the server for it to unload.")
        _note_change("removed", row["kind"], row["title"])
    return web.json_response({"ok": True, "removed": row, "notes": notes})


# ---------------------------------------------------------------------------
# Routes: API — scripts written into the world (panel/worldscripts.py)
# ---------------------------------------------------------------------------
# How long a reload is listened to for its errors. Skript says when it is
# done; the data pack loader says nothing on success, so a clean reload costs
# the whole window.
SCRIPT_LISTEN_S = 4.0
SCRIPT_SETTLE_S = 0.8


def _script_run(command: str, listen: bool) -> str:
    if listen:
        return console_reply.command(
            _rcon_sync, command, MC_CONSOLE_LOG, always=True, wait=SCRIPT_LISTEN_S,
            settle=SCRIPT_SETTLE_S,
            until=worldscripts.SKRIPT_DONE if command.startswith("sk ") else None)
    return _rcon_sync(command)


def _script_refusal(exc: "worldscripts.ScriptError") -> web.Response:
    body: dict = {"error": str(exc)}
    if exc.errors:
        body["errors"] = exc.errors
    return web.json_response(body, status=exc.status)


async def api_scripts_list(_: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(worldscripts.listing, MC_SERVER_DIR))


async def api_scripts_write(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    ctx = _addon_context()
    try:
        answer = await asyncio.to_thread(
            worldscripts.write, MC_SERVER_DIR, _level_name(), ctx.version,
            body.get("kind"), body.get("name"), body.get("content"), _script_run,
            str(body.get("by") or ""))
    except worldscripts.ScriptError as exc:
        return _script_refusal(exc)
    log.info("Script written: %s %s", _for_log(answer["kind"]), _for_log(answer["name"]))
    return web.json_response({"ok": True, **answer})


async def api_scripts_remove(request: web.Request) -> web.Response:
    ctx = _addon_context()
    try:
        answer = await asyncio.to_thread(
            worldscripts.remove, MC_SERVER_DIR, _level_name(), ctx.version,
            request.match_info["kind"], request.match_info["name"], _script_run)
    except worldscripts.ScriptError as exc:
        return _script_refusal(exc)
    log.info("Script removed: %s %s", _for_log(answer["kind"]), _for_log(answer["removed"]))
    return web.json_response({"ok": True, **answer})


async def api_health(_: web.Request) -> web.Response:
    """Liveness for the Supervisor watchdog. Public, and says nothing.

    Deliberately not a status endpoint: anything that reported the world
    name, player list or server version here would be handing the LAN the
    reconnaissance the gate above exists to withhold.
    """
    return web.json_response({"ok": True})


async def serve_pack(request: web.Request) -> web.Response:
    """Public endpoint Minecraft clients fetch the pack from. No auth — packs
    are by definition public assets the server hands to anyone who joins."""
    name = request.match_info["name"]
    if not VALID_PACK_NAME.match(name):
        return web.Response(status=400, text="invalid name")
    target = _under(MC_RESOURCE_PACKS, name)
    if not target.is_file():
        return web.Response(status=404, text="not found")
    return web.FileResponse(target, headers={
        "Content-Type": "application/zip",
        "Cache-Control": "public, max-age=86400",
    })


# ---------------------------------------------------------------------------
# Routes: API — world import (upload a .zip → switchable world)
# ---------------------------------------------------------------------------
MAX_WORLD_ZIP_SIZE = 2 * 1024 * 1024 * 1024  # 2 GB


def _find_world_root(extracted: Path) -> Path | None:
    """Inside an extracted zip, locate the world: the folder with its
    level.dat. None when there is none; ImportRefused when there are several
    and nothing says which.

    The folder may be the zip itself, one level deep (most common — players
    zip the world folder), or deeper (re-zipped backups). The one nearest the
    top counts. Paper's `<world>_nether` and `<world>_the_end` have a
    level.dat too and belong to the world beside them; a server's folder says
    in its server.properties which world is the one it ran.
    """
    found = sorted((p.parent for p in extracted.rglob("level.dat")),
                   key=lambda p: (len(p.parts), str(p)))
    top = [p for p in found if len(p.parts) == len(found[0].parts)]
    if len(top) > 1:
        named = _imported_properties(top[0].parent / "server.properties").get("level-name", "")
        level = _snapshot_level([p.name for p in top], named)
        if level is None or len({p.parent for p in top}) > 1:
            raise ImportRefused("the zip holds more than one world ("
                                + ", ".join(p.name for p in top[:5])
                                + ") — import them one at a time")
        top = [p for p in top if p.name == level]
    return top[0] if top else None


def _imported_properties(path: Path) -> dict[str, str]:
    """The settings in a zip's server.properties this panel would let a
    person make, checked the same way, and the name of the world folder in
    it; anything else stays behind."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return {}
    out: dict[str, str] = {}
    for line in lines:
        key, eq, value = line.partition("=")
        key, value = key.strip(), _unescape_java_property(value)
        kind = "str" if key == "level-name" else EDITABLE_PROP_TYPES.get(key)
        if eq and kind and (key == "motd" or _validate_prop_value(key, value, kind) is None):
            out[key] = value
    pack = re.search(r"/pack/([^/]+)$", out.get("resource-pack", ""))
    if pack and not (VALID_PACK_NAME.match(pack.group(1))
                     and (MC_RESOURCE_PACKS / pack.group(1)).is_file()):
        # A pack the other panel handed out: nobody can fetch it from here,
        # and with require-resource-pack on nobody could join.
        for key in ("resource-pack", "resource-pack-sha1", "require-resource-pack"):
            out.pop(key, None)
    return out


class ImportRefused(ValueError):
    """The zip cannot become a world; the message is for the person."""


def _unpack_import(upload: Path, target: Path) -> dict[str, str]:
    """Make a new profile of an uploaded zip, whole or not at all; the
    settings it brought. Runs in a thread, and unpacks beside the worlds:
    the last step is then a rename and not a copy."""
    MC_WORLDS_DIR.mkdir(parents=True, exist_ok=True)
    for stale in MC_WORLDS_DIR.glob(".import-*"):
        # Of an import that was cut off. One still at work is younger.
        if time.time() - stale.stat().st_mtime > 86400:
            shutil.rmtree(stale, ignore_errors=True)
    work = Path(tempfile.mkdtemp(prefix=".import-", dir=MC_WORLDS_DIR))
    extracted = work / "zip"
    extracted.mkdir()
    try:
        with zipfile.ZipFile(upload) as zf:
            # Guard against zip-slip: refuse any member that resolves
            # outside the folder.
            for member in zf.namelist():
                resolved = (extracted / member).resolve()
                if extracted.resolve() not in resolved.parents \
                   and resolved != extracted.resolve():
                    raise ImportRefused(f"zip contains unsafe path: {member}")
            need, free = sum(i.file_size for i in zf.infolist()), shutil.disk_usage(work).free
            if need > free:
                raise ImportRefused(f"the world needs {need / 1e9:.1f} GB unpacked and "
                                    f"{free / 1e9:.1f} GB of disk space is free")
            zf.extractall(extracted)
        world_src = _find_world_root(extracted)
        if world_src is None:
            raise ImportRefused("no level.dat found in the zip — not a Minecraft world")
        return _place_import(world_src, extracted, work / "profile", target)
    except zipfile.BadZipFile as exc:
        raise ImportRefused("file is not a valid .zip") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _place_import(world_src: Path, extracted: Path, building: Path, target: Path) -> dict[str, str]:
    """Move an extracted world, its dimensions and its settings into a new
    profile. The world gets the name `world`, whatever the zip called it."""
    beside = world_src != extracted
    props = _imported_properties(world_src.parent / "server.properties") if beside else {}
    parts = {"world" + s: world_src.with_name(world_src.name + s)
             for s in _DIMENSIONS[1:]} if beside else {}
    building.mkdir()
    for name, src in {"world": world_src, **parts}.items():
        if src.is_dir():
            os.rename(src, building / name)
    # Standard skeleton.
    (building / "plugins").mkdir()
    (building / "mods").mkdir()
    if props:
        props["level-name"] = "world"
        (building / "server.properties").write_text(
            "# server.properties — from the imported zip\n"
            + "".join(_property_line(k, v) + "\n" for k, v in sorted(props.items())))
    os.rename(building, target)
    return props


async def api_worlds_import(request: web.Request) -> web.Response:
    """Accept a multipart upload of a Minecraft world `.zip` and stage it as
    a new switchable world profile. The new profile is empty otherwise — the
    operator should switch to it (panel → Worlds → Switch) to boot in."""
    reader = await request.multipart()
    name: str | None = None
    upload_path: Path | None = None
    total = 0
    async for part in reader:
        if part.name == "name":
            name = (await part.text()).strip()
        elif part.name == "file":
            handle = tempfile.NamedTemporaryFile(
                delete=False, suffix=".zip", dir="/tmp",
            )
            upload_path = Path(handle.name)
            try:
                while True:
                    chunk = await part.read_chunk(256 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_WORLD_ZIP_SIZE:
                        handle.close()
                        upload_path.unlink(missing_ok=True)
                        return web.json_response(
                            {"error": f"upload exceeds {MAX_WORLD_ZIP_SIZE // (1024**3)} GB limit"},
                            status=413,
                        )
                    handle.write(chunk)
            finally:
                handle.close()

    if not name or not VALID_WORLD_NAME.match(name):
        if upload_path:
            upload_path.unlink(missing_ok=True)
        return web.json_response(
            {"error": "name must match 1-32 chars of A-Z a-z 0-9 _ -"},
            status=400,
        )
    if upload_path is None:
        return web.json_response({"error": "no file uploaded"}, status=400)

    target_dir = _under(MC_WORLDS_DIR, name)
    if target_dir.exists():
        upload_path.unlink(missing_ok=True)
        return web.json_response(
            {"error": f"world '{name}' already exists — pick a different name"},
            status=409,
        )

    try:
        settings = await asyncio.to_thread(_unpack_import, upload_path, target_dir)
        # setup-server-properties.sh seeds what the zip did not say on first boot.
        _under(MC_BACKUPS_ROOT, name).mkdir(parents=True, exist_ok=True)
        size = await asyncio.to_thread(
            lambda: sum(p.stat().st_size for p in target_dir.rglob("*") if p.is_file()))
    except ImportRefused as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except (OSError, RuntimeError, NotImplementedError, zlib.error) as exc:
        # A full disk, a damaged file in the zip, or one with a password.
        return web.json_response({"error": f"the world could not be unpacked: {exc}"}, status=500)
    finally:
        upload_path.unlink(missing_ok=True)

    return web.json_response({
        "ok": True,
        "name": name,
        "size_bytes": size,
        "message": (
            f"World '{name}' imported{' with its settings' if settings else ''}. Switch to it "
            f"from the Worlds tab to boot in (the add-on restarts; ~30s)."
            + (" Minecraft accounts are not checked in it (online-mode is off)."
               if settings.get("online-mode") == "false" else "")
            + (" Its whitelist is on and starts empty: add your players on the Players tab "
               "once it runs." if settings.get("white-list") == "true" else "")
        ),
    })


# ---------------------------------------------------------------------------
# Routes: API — curated / featured worlds (one-click installs, e.g. Drehmal)
# ---------------------------------------------------------------------------
# Catalog of installable worlds + the installer script. The installer downloads
# a complete world (with bundled datapacks), hosts the resource pack, and — so
# Bedrock (iPad/iPhone) clients get textures with zero install — converts the
# pack to Bedrock and drops it in the world's Geyser packs folder.
CURATED_WORLDS_FILE = Path(os.environ.get(
    "CURATED_WORLDS_FILE", str(SCRIPTS_DIR / "curated-worlds.json")))
CURATED_INSTALLER = SCRIPTS_DIR / "install-curated-world.sh"

# Single-flight install state. Drehmal is ~1.5 GB so installs run in the
# background and the panel polls /api/curated-worlds/install-status. Only one
# install at a time (they all write under /config and share the cache).
_CURATED_INSTALL: dict = {
    "id": None, "world": None, "status": "idle", "message": "",
    "error": None, "log": [], "started": 0, "finished": 0,
}


def _load_curated_catalog() -> dict:
    data = _read_json(CURATED_WORLDS_FILE, {})
    worlds = data.get("worlds") if isinstance(data, dict) else None
    return worlds if isinstance(worlds, dict) else {}


def _read_world_curated(name: str) -> dict | None:
    """Return the .curated.json marker for a world profile, or None."""
    marker = _under(MC_WORLDS_DIR, name, ".curated.json")
    if not marker.is_file():
        return None
    data = _read_json(marker, {})
    return data if isinstance(data, dict) and data else None


def _curated_installed_map() -> dict[str, str]:
    """Map curated id -> the world profile name it's installed as (by reading
    each profile's .curated.json marker)."""
    out: dict[str, str] = {}
    if not MC_WORLDS_DIR.is_dir():
        return out
    for child in MC_WORLDS_DIR.iterdir():
        if not child.is_dir():
            continue
        marker = _read_world_curated(child.name)
        if marker and marker.get("id"):
            out.setdefault(str(marker["id"]), child.name)
    return out


async def api_curated_list(_: web.Request) -> web.Response:
    catalog = _load_curated_catalog()
    installed = _curated_installed_map()
    items = []
    for cid, entry in catalog.items():
        if not isinstance(entry, dict):
            continue
        items.append({
            "id": cid,
            "name": entry.get("name", cid),
            "version": entry.get("version", ""),
            "tagline": entry.get("tagline", ""),
            "description": entry.get("description", ""),
            "homepage": entry.get("homepage", ""),
            "credits": entry.get("credits", ""),
            "server_type": entry.get("server_type", ""),
            "minecraft_version": entry.get("minecraft_version", ""),
            "size_estimate_mb": entry.get("size_estimate_mb"),
            "notes": entry.get("notes", ""),
            "installed_as": installed.get(cid),
        })
    return web.json_response({"worlds": items, "install": _CURATED_INSTALL})


def _curated_log(line: str) -> None:
    log = _CURATED_INSTALL["log"]
    log.append(line)
    del log[:-200]  # keep the tail bounded
    _CURATED_INSTALL["message"] = line


async def _apply_curated_resource_pack(world_name: str, cid: str, host: str,
                                       port: int) -> None:
    """After a successful install, write the (Java) resource-pack URL + SHA-1
    into the new world's server.properties so Java clients auto-download it.
    Bedrock clients are served the converted pack by Geyser separately."""
    catalog = _load_curated_catalog()
    entry = catalog.get(cid, {})
    rp = entry.get("resource_pack") if isinstance(entry, dict) else None
    if not isinstance(rp, dict):
        return
    rp_name = rp.get("name") or f"{cid}-resource-pack.zip"
    pack = _under(MC_RESOURCE_PACKS, rp_name)
    if not pack.is_file():
        return
    props_path = _under(MC_WORLDS_DIR, world_name, "server.properties")
    props: dict[str, str] = {}
    if props_path.is_file():
        for line in props_path.read_text().splitlines():
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            props[k.strip()] = v
    props["resource-pack"] = f"http://{host}:{port}/pack/{rp_name}"
    props["resource-pack-sha1"] = _pack_sha1(pack)
    props.setdefault("require-resource-pack", "false")
    lines = [
        "# server.properties — curated world; resource pack staged by panel.",
        f"# {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
    ]
    lines.extend(f"{k}={props[k]}" for k in sorted(props))
    props_path.write_text("\n".join(lines) + "\n")


async def _run_curated_install(cid: str, world_name: str, host: str,
                               port: int) -> None:
    proc = await asyncio.create_subprocess_exec(
        str(CURATED_INSTALLER), cid, world_name,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ},
    )
    assert proc.stdout is not None
    async for raw in proc.stdout:
        _curated_log(raw.decode("utf-8", "replace").rstrip("\n"))
    rc = await proc.wait()
    _CURATED_INSTALL["finished"] = int(time.time())
    if rc == 0:
        try:
            await _apply_curated_resource_pack(world_name, cid, host, port)
        except Exception as exc:  # noqa: BLE001
            _curated_log(f"WARN: could not stage resource-pack URL: {exc}")
        _CURATED_INSTALL["status"] = "done"
        _CURATED_INSTALL["message"] = (
            f"Installed '{cid}' as world '{world_name}'. Switch to it from the "
            f"Worlds tab to play."
        )
    else:
        _CURATED_INSTALL["status"] = "error"
        _CURATED_INSTALL["error"] = f"installer exited {rc}"


async def api_curated_install(request: web.Request) -> web.Response:
    cid = request.match_info["id"]
    if not VALID_WORLD_NAME.match(cid):
        return web.json_response({"error": "invalid id"}, status=400)
    catalog = _load_curated_catalog()
    if cid not in catalog:
        return web.json_response({"error": f"unknown curated world '{cid}'"}, status=404)
    if _CURATED_INSTALL["status"] == "running":
        return web.json_response(
            {"error": "another install is already running", "install": _CURATED_INSTALL},
            status=409,
        )
    body = await request.json() if await request.read() else {}
    world_name = str(body.get("name") or cid).strip()
    if not VALID_WORLD_NAME.match(world_name):
        return web.json_response({"error": "invalid world name"}, status=400)
    if _under(MC_WORLDS_DIR, world_name).exists():
        return web.json_response(
            {"error": f"a world named '{world_name}' already exists"}, status=409)

    # The resource-pack URL we stamp into the world points back here
    # (host_network: true makes :8099 LAN-reachable), never at the request's
    # Host, which through ingress is however the browser opened Home Assistant.
    host = str(body.get("host") or _lan_address()).split(":", 1)[0]
    try:
        port = int(body.get("port") or 8099)
    except (TypeError, ValueError):
        port = 8099

    _CURATED_INSTALL.update({
        "id": cid, "world": world_name, "status": "running",
        "message": "starting…", "error": None, "log": [],
        "started": int(time.time()), "finished": 0,
    })
    asyncio.create_task(_run_curated_install(cid, world_name, host, port))
    return web.json_response({"ok": True, "install": _CURATED_INSTALL})


async def api_curated_install_status(_: web.Request) -> web.Response:
    return web.json_response(_CURATED_INSTALL)


# ---------------------------------------------------------------------------
# The world-activity layer (mcworld.py): the world's senses and the
# build log. The collector runs on its own thread in this process (started
# from main(), never by build_app, so the tests' app polls nothing): RCON
# every few seconds only while somebody is on, once a minute otherwise.
# ---------------------------------------------------------------------------
WORLD_FILE = MC_PANEL_STATE / "world.json"
MC_WWW_DIR = Path(os.environ.get("MC_WWW_DIR", "/config/www/minecraft"))
MC_WWW_URL = "/local/minecraft"
_JOB_ID = re.compile(r"^[0-9]{8}-[0-9a-f]{6}$")
_WORLD: dict = {"collector": None, "thread": None, "stop": None}


def _level_name() -> str:
    return _safe_level_name(_read_properties().get("level-name", ""))


def _safe_level_name(name: str) -> str:
    name = name or "world"
    return name if re.fullmatch(r"[A-Za-z0-9._ -]{1,64}", name) and ".." not in name else "world"


def _world() -> "mcworld.WorldCollector":
    """The one collector (made on first use; it polls only on its thread)."""
    col = _WORLD["collector"]
    if col is None:
        def factory():
            return Rcon(RCON_HOST, _rcon_password(), port=RCON_PORT, timeout=3)
        col = mcworld.WorldCollector(
            rcon_factory=factory, server_dir=MC_SERVER_DIR, out_path=WORLD_FILE,
            log_paths=[MC_SERVER_DIR / "logs" / "latest.log", MC_CONSOLE_LOG],
            backup_dir=MC_BACKUP_DIR, level_name=_level_name, read_nbt=mcmap.read_nbt_file)
        col.live = _live_players
        col.live_world = lambda: _sight().overworld()
        _WORLD["collector"] = col
    return col


def _world_loop(stop) -> None:
    col = _world()
    hands = _companion()
    index = _atlas()
    pointer = _pointer()
    _EVENTS.start()
    while not stop.wait(min(hands.interval(mcworld.LOG_INTERVAL), pointer.interval())):
        try:
            col.step()
        except Exception as exc:  # noqa: BLE001 — one bad beat is not the end
            logging.warning("world collector: %s", _for_log(exc))
        try:
            hands.step()
        except Exception as exc:  # noqa: BLE001 — nor is one bad beat of the companion's
            logging.warning("companion: %s", _for_log(str(exc)))
        try:
            _next_join_step(col)
        except Exception as exc:  # noqa: BLE001 — nor of what waits for a join
            logging.warning("next join: %s", _for_log(str(exc)))
        try:
            pointer.step()
        except Exception as exc:  # noqa: BLE001 — nor the spyglass's
            logging.warning("spyglass: %s", _for_log(str(exc)))
        try:
            index.step()
        except Exception as exc:  # noqa: BLE001 — nor the atlas's
            logging.warning("atlas: %s", _for_log(str(exc)))
    col.close()


_NEXT_JOIN: dict = {}
# How the server says a waiting game mode or item went through; it says
# nothing at all when nothing had to change.
_WENT_THROUGH = {"gamemode": re.compile(r"set\b|$", re.I), "give": re.compile(r"gave\b|$", re.I)}


def _next_join() -> "nextjoin.NextJoin":
    # One for the world thread and the requests alike: `setdefault` keeps the
    # first when both ask at once.
    return _NEXT_JOIN.get("waiting") or _NEXT_JOIN.setdefault(
        "waiting", nextjoin.NextJoin(_world().data_dir))


def _next_join_step(col) -> None:
    """Carries out what waited for whoever is on now, beside the world
    thread: a skin alone can take half a minute."""
    import threading
    waiting = _next_join()
    for item in waiting.expired():
        col.record({"kind": "next_join", "player": item["player"], "text":
                    f"{item['player']} did not join for {nextjoin.KEEP_S // 86400} days, so what "
                    f"was waiting was dropped: {nextjoin.describe(item)}."})
    if not col.reachable:
        return
    due = waiting.due(dict(col.sessions))
    if due:
        threading.Thread(target=_next_join_deliver, args=(col, waiting, due),
                         name="next-join", daemon=True).start()


def _next_join_deliver(col, waiting, due: list) -> None:
    for player, item in due:
        what = nextjoin.describe(item) + (f" (asked by {item['by']})" if item.get("by") else "")
        try:
            note = _next_join_do(player, item)
            text = f"{player} is on, so what was waiting was done: {what}.{note}"
        except Exception as exc:  # noqa: BLE001 — whatever stopped it is what is said
            why = (str(exc).strip() or "The server did not answer").splitlines()[0][:200]
            again = waiting.refused(item, why)
            text = (f"{player} is on, but what was waiting did not go through: {what}. "
                    f"{why.rstrip('.')}. "
                    + ("It is tried again the next time they join." if again else
                       "It is not tried again."))
        col.record({"kind": "next_join", "player": player, "text": text[:400]})
    col.write()


def _next_join_do(player: str, item: dict) -> str:
    """One waiting change, carried out; raises with the reason when the
    server did not take it. Answers what is not certain about it, or ''."""
    kind = item["kind"]
    if kind == "message":
        out = _companion().say(player, item["message"], item.get("name"), item.get("colour"),
                               bool(item.get("chime")), item.get("by") or "")
        if not out["sent"]:
            raise RuntimeError("They left before it could be said.")
        return ""
    if kind == "skin":
        if skins.installed(MC_SERVER_DIR) is False:
            raise RuntimeError(skins.NOT_INSTALLED)
        out = skins.apply(_rcon_sync, item["skin"], player, MC_CONSOLE_LOG, MC_SERVER_DIR)
        if out["worked"] is False:
            raise RuntimeError(out["reply"])
        return "" if out["worked"] else \
            f" {skins.unsure(MC_SERVER_DIR, player, skins.SKIN_WAIT_S)}"
    who = companion.quote_name(player)
    reply = console_reply.plain(_rcon_sync(
        f"minecraft:gamemode {item['gamemode']} {who}" if kind == "gamemode" else
        f"minecraft:give {who} {item['item']} {item['amount']}") or "").strip()
    if not _WENT_THROUGH[kind].match(reply):
        raise RuntimeError(reply)
    return ""


def _wait_for_join(player: str, kind: str, asked: dict, by: str = "") -> tuple[dict, str]:
    """Keeps one change for a player's next join: it, and what to say of it."""
    if kind == "skin" and skins.installed(MC_SERVER_DIR) is False:
        raise nextjoin.NextJoinError(skins.NOT_INSTALLED)
    name = nextjoin.same_player(player, [p["name"] for p in _known_players([])])
    known, name = name is not None, name or player
    item = _next_join().add(name, kind, asked, by)
    _world().write()
    return item, (f"{name} is not playing, so this waits for the next time they join, for up to "
                  f"{nextjoin.KEEP_S // 86400} days. The panel's Players tab shows it, and can "
                  "cancel it."
                  + ("" if known else
                     f" Nobody called {name} has played here yet, so check the name."))


def _playing(player) -> bool:
    return nextjoin.same_player(player, list(_world().sessions)) is not None


async def api_next_join_add(request: web.Request) -> web.Response:
    """Keep a change until its player joins; `{on: true}`, and nothing kept,
    when they are playing: whoever asks then does it the ordinary way."""
    body = await _json_body(request)
    player = str(body.get("player") or "").strip()
    if _playing(player):
        return web.json_response({"on": True})
    try:
        item, note = await asyncio.to_thread(_wait_for_join, player, str(body.get("kind") or ""),
                                             body, str(body.get("by") or ""))
    except nextjoin.NextJoinError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"waiting": item, "note": note}, status=201)


async def api_next_join_cancel(request: web.Request) -> web.Response:
    item = await asyncio.to_thread(_next_join().cancel, request.match_info["id"])
    if item is None:
        return web.json_response({"error": "That is not waiting any more."}, status=404)
    col = _world()
    col.record({"kind": "next_join", "player": item["player"], "text":
                f"Cancelled before {item['player']} joined: {nextjoin.describe(item)}."})
    await asyncio.to_thread(col.write)
    return web.json_response({"cancelled": item["id"]})


async def _start_world_watch(_app: web.Application) -> None:
    import threading
    stop = threading.Event()
    thread = threading.Thread(target=_world_loop, args=(stop,), name="world", daemon=True)
    _WORLD.update(stop=stop, thread=thread)
    thread.start()


async def _stop_world_watch(_app: web.Application) -> None:
    if _WORLD["stop"] is not None:
        _WORLD["stop"].set()


async def api_world(_: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_world().snapshot))


async def api_world_journal(request: web.Request) -> web.Response:
    col = _world()
    day = request.query.get("day", "")
    if not day:
        return web.json_response({"days": col.journal.days()})
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        return web.json_response({"error": "day is YYYY-MM-DD."}, status=400)
    events = await asyncio.to_thread(col.journal.events, day)
    summary = await asyncio.to_thread(col.journal.summary, day, dict(col.sessions))
    return web.json_response({"day": day, "summary": summary, "events": events})


def _job_id(request: web.Request) -> str:
    job_id = request.match_info["id"]
    if not _JOB_ID.match(job_id):
        raise web.HTTPNotFound(text=json.dumps({"error": "No such job."}),
                               content_type="application/json")
    return job_id


def _picture_path(job_id: str) -> Path:
    """Where a job's picture lives, refused unless it is directly inside MC_WWW_DIR."""
    base = os.path.realpath(MC_WWW_DIR)
    full = os.path.normpath(os.path.join(base, f"{job_id}.png"))
    if not _JOB_ID.match(job_id) or not full.startswith(base + os.sep):
        raise ValueError(f"not a job id: {job_id!r}")
    return Path(full)


async def _json_body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text=json.dumps({"error": "The body is not JSON."}),
                                 content_type="application/json") from None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text=json.dumps({"error": "The body is a JSON object."}),
                                 content_type="application/json")
    return body


async def api_builds_list(request: web.Request) -> web.Response:
    col = _world()
    status = request.query.get("status") or None
    if status and status not in mcworld.STATUSES:
        return web.json_response({"error": f"status is one of {', '.join(mcworld.STATUSES)}."},
                                 status=400)
    try:
        limit = max(1, min(mcworld.MAX_JOBS, int(request.query.get("limit", "50"))))
    except ValueError:
        limit = 50
    jobs = await asyncio.to_thread(col.builds.list, status, limit)
    return web.json_response({"jobs": jobs, "current": col.builds.current()})


async def api_builds_get(request: web.Request) -> web.Response:
    job = _world().builds.get(_job_id(request))
    if job is None:
        return web.json_response({"error": "No such job."}, status=404)
    return web.json_response({"job": job})


def _after_build_change(col, job: dict, was: str | None) -> None:
    col.build_changed(job, was)
    if job.get("status") == "done" and was != "done" and job.get("bounds"):
        asyncio.get_running_loop().run_in_executor(None, _render_job, job["id"], True)


async def api_builds_create(request: web.Request) -> web.Response:
    col = _world()
    body = await _json_body(request)
    try:
        job = await asyncio.to_thread(col.builds.create, body)
    except mcworld.BuildError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    _after_build_change(col, job, None)
    return web.json_response({"job": job}, status=201)


async def api_builds_update(request: web.Request) -> web.Response:
    col = _world()
    job_id = _job_id(request)
    body = await _json_body(request)
    before = col.builds.get(job_id)
    if before is None:
        return web.json_response({"error": "No such job."}, status=404)
    try:
        job = await asyncio.to_thread(col.builds.update, job_id, body)
    except mcworld.BuildError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    _after_build_change(col, job, before.get("status"))
    return web.json_response({"job": job})


async def api_builds_delete(request: web.Request) -> web.Response:
    col = _world()
    job_id = _job_id(request)
    if not await asyncio.to_thread(col.builds.delete, job_id):
        return web.json_response({"error": "No such job."}, status=404)
    try:
        _picture_path(job_id).unlink()
    except OSError:
        # The job had no picture; the job itself is what was asked to go.
        pass
    col.write()
    return web.json_response({"ok": True})


def _render_job(job_id: str, save_first: bool = False) -> dict:
    """Draw a job's box from above into /config/www/minecraft/<id>.png."""
    col = _world()
    job = col.builds.get(job_id)
    if job is None:
        return {"error": "No such job."}
    if not job.get("bounds"):
        return {"error": "The job has no bounds to draw."}
    if save_first:
        # The world on disk is the world as of the last save; a build that
        # just finished is likely still only in memory. `save-all flush`
        # waits for the write, where a bare `save-all` returned at once and
        # Paper saved in the background: three seconds later most of a large
        # build was not on disk yet, and its picture came out empty (1581).
        fresh_read()
        save_world()
    out = _picture_path(job_id)
    sight = _sight()
    try:
        # The running server first (BRUH Sight): the build as it is now.
        result = mcmap.render_bounds(
            world_dir(), job["bounds"], out,
            live=lambda dim, box: sight.tops(dim, box, lambda n: n in mcmap.AIR))
    except OSError as exc:
        result = {"error": f"The picture could not be written: {exc}"}
    if result.get("error"):
        col.builds.update(job_id, {"image_note": result["error"]})
    else:
        stamp = int(out.stat().st_mtime)
        col.builds.update(job_id, {"image": f"{MC_WWW_URL}/{job_id}.png?v={stamp}",
                                   "image_note": ""})
    col.write()
    return result


async def api_builds_render(request: web.Request) -> web.Response:
    job_id = _job_id(request)
    result = await asyncio.to_thread(_render_job, job_id)
    if result.get("error"):
        status = 404 if result["error"] == "No such job." else 409
        return web.json_response(result, status=status)
    return web.json_response({"job": _world().builds.get(job_id), **result})


# ---------------------------------------------------------------------------
# The game, told to Home Assistant, and the companion's hands (companion.py).
#
# Every game happening the collector reads is a neutral Home Assistant event
# — bruh_minecraft_chat, _join, _leave, _death, _advancement and _place (and
# _answer when a choice pad is answered, _signal when a command block says
# `bruh:signal`) — with no scoring, caps or persona,
# whether or not anything listens. A companion (brAIn's, when brAIn is
# installed) listens and acts only through the integration's services,
# which reach the routes below. With no brAIn installed the panel shows no
# companion and nothing here logs a word: a server is still a server.
# ---------------------------------------------------------------------------
GAME_EVENTS = ("join", "leave", "death", "advancement", "chat", "place", "point", "signal")
EVENT_QUEUE = 500


def _core_api(method: str, path: str, body: dict | None = None, timeout: float = 3) -> dict | None:
    """Home Assistant's REST API through the Supervisor (homeassistant_api)."""
    import urllib.request
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        return None
    base = os.environ.get("HA_BASE_URL", "http://supervisor/core/api")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode() or "{}"
    answer = json.loads(text)
    return answer if isinstance(answer, dict) else {"result": answer}


class _EventSender:
    """Fires Home Assistant events off the world thread: a slow Core never
    delays a beat, a missing one costs nothing, and none of it is logged —
    an event nobody can hear is not an error on a server with no companion."""

    def __init__(self, post=None):
        import queue
        self.queue: "queue.Queue[tuple[str, dict]]" = queue.Queue(maxsize=EVENT_QUEUE)
        self.post = post or (lambda name, data: _core_api("POST", f"/events/{name}", data))
        self.thread = None
        self.sent = 0
        self.dropped = 0

    def fire(self, name: str, data: dict) -> None:
        try:
            self.queue.put_nowait((name, data))
        except Exception:  # noqa: BLE001 — a full queue drops this (the newest) event, never the game
            self.dropped += 1

    def start(self) -> None:
        import threading
        if self.thread is not None:
            return
        self.thread = threading.Thread(target=self._run, name="game-events", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        while True:
            name, data = self.queue.get()
            try:
                self.post(name, data)
                self.sent += 1
            except Exception:  # noqa: BLE001 — Home Assistant away: the event is dropped
                self.dropped += 1


_EVENTS = _EventSender()


def _ha_events_on() -> bool:
    return os.environ.get("ENABLE_HA_INTEGRATION", "true").lower() != "false"


def game_event(ev: dict, verified=None, world: str = "") -> tuple[str, dict] | None:
    """The Home Assistant event for one collector event, or None.

    `verified(player)` is the account check, `(bool, why)`: whether the
    server checks the account behind that name, carried on chat and join so
    a companion knows whether a name may be believed. A line with no player
    carries none.
    """
    kind = str(ev.get("kind") or "")
    if kind not in GAME_EVENTS:
        return None
    t = int(ev.get("t") or time.time())
    data: dict = {"player": ev.get("player"), "t": t,
                  "time": datetime.fromtimestamp(t, timezone.utc).isoformat(),
                  "world": world}
    if kind == "chat":
        cap = companion.PARTS_CAP if ev.get("parts") else mcworld.CHAT_CAP
        data["text"] = str(ev.get("said") if ev.get("said") is not None
                           else str(ev.get("text") or "").split(": ", 1)[-1])[:cap]
        data["name"] = ev.get("shown") or ev.get("player")
        if ev.get("parts"):
            data["parts"] = int(ev["parts"])     # one message typed as numbered lines
    elif kind == "leave":
        data["seconds"] = ev.get("seconds")
    elif kind == "death":
        data["text"] = str(ev.get("text") or "")[:240]
    elif kind == "advancement":
        data["what"] = str(ev.get("what") or "")[:120]
        data["text"] = str(ev.get("text") or "")[:240]
    elif kind == "place":
        data["place"] = str(ev.get("place") or "")[:60]
        data["dimension"] = ev.get("dimension")
    elif kind == "signal":
        # A command block's `say bruh:signal <name> [data]` (#777): nobody
        # to name, no account to check — as trusted as a command block.
        data.pop("player", None)
        data["name"] = str(ev.get("name") or "")[:40]
        data["data"] = str(ev.get("data") or "")[:mcworld.SIGNAL_DATA_CAP]
        return "bruh_minecraft_signal", data
    elif kind == "point":
        # A spyglass use (spyglass.Pointer): what was hit, and where that is.
        data["name"] = ev.get("shown") or ev.get("player")
        for key in ("dimension", "target", "building", "room", "eye", "yaw", "pitch"):
            data[key] = ev.get(key)
    # A line the collector could not tie to a player (a nickname a server
    # script shows) has no account to check, so it carries no verdict at all:
    # `verified: false` would read as "somebody playing whose name the server
    # does not check" and be refused, where an absent one is the game's own
    # scope.
    if kind in ("chat", "join", "point") and verified is not None and ev.get("player"):
        ok, why = verified(ev.get("player"))
        data["verified"] = bool(ok)
        if not ok:
            data["why_unverified"] = why
    return f"bruh_minecraft_{kind}", data


def _parts_thought(hands, player: str, state: str, text: str) -> None:
    """A message in parts, acknowledged where the companion's thoughts go
    (the bubble, else the action bar): never a chat line per part."""
    ident = hands.identity()
    try:
        companion_thought({"player": player, "state": state, "text": text, "key": "talk",
                           "name": ident["name"], "colour": ident["colour"]})
    except Exception:  # noqa: BLE001 — an acknowledgement that did not show changes nothing
        pass


def _said(ev: dict) -> str:
    """What a chat line says, without the name in front of it."""
    return str((ev.get("said") if ev.get("said") is not None
                else str(ev.get("text") or "").split(": ", 1)[-1]) or "")


def _hear_parts(ev: dict, hands) -> dict | None:
    """A chat line through the player's message in parts (companion.ChatParts):
    the line as it was, the whole message on "end", or None while it is held."""
    player = str(ev.get("player") or "")
    what, got = hands.parts.hear(player, _said(ev))
    if what == "held":
        _parts_thought(hands, player, "working",
                       f"Got part {got}. Say end when you're done, or cancel.")
        return None
    if what == "cancelled":
        _parts_thought(hands, player, "done", "Dropped that message.")
        return None
    if what == "send":
        text, n = got
        return {**ev, "said": text, "text": f"{player}: {text}", "parts": n}
    return ev


def _on_world_event(ev: dict) -> None:
    hands = _COMPANION["hands"]
    if (ev.get("kind") == "chat" and ev.get("player") and hands is not None
            and hands.hear_number(ev["player"], _said(ev))):
        return      # an answer to its question, not something said to anybody
    if not _ha_events_on():
        return
    if (ev.get("kind") == "chat" and ev.get("player") and hands is not None
            and hands.identity().get("active")):
        ev = _hear_parts(ev, hands)
        if ev is None:
            return
    out = game_event(ev, hands.verified if hands is not None else None,
                     world=_world().level_name())
    if out is not None:
        _EVENTS.fire(*out)


def _companion_emit(name: str, data: dict) -> None:
    if _ha_events_on():
        _EVENTS.fire(name, data)


def _companion_snapshot(change: str = "", job: str | None = None) -> str | None:
    """A backup before a large change, named for it and its job (one line
    each, for the Backups tab): None when it worked, else why not."""
    import subprocess
    named = {"BACKUP_CHANGE": " ".join(str(change or "").split())[:60],
             "BACKUP_JOB": job if job and companion._JOB.match(job) else ""}
    try:
        proc = subprocess.run([str(SCRIPTS_DIR / "backup.sh")], capture_output=True,
                              text=True, timeout=900,
                              env={**os.environ, "BACKUP_KIND": "before a companion change", **named})
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)[:200]
    return None if proc.returncode == 0 else (proc.stdout or proc.stderr or "")[-200:]


# A save is asked for at most this often: a large edit reads its undo
# snapshot one chunk column at a time, and the spyglass reads before each
# ray, and one `save-all flush` covers them all.
SAVE_FRESH_S = 3.0
# How long a `save-all flush` is waited for. A busy server (the time BRUH
# Sight stops answering) takes more than ten seconds to write every loaded
# chunk; given up on, the read that follows saw the save before it — a box
# full of blocks read as air, and an edit "changed 0" (#1159).
SAVE_WAIT_S = 40
_SAVED: dict = {"at": -1e12}


def save_world() -> bool:
    """`save-all flush` (it waits for the write) unless one just ran.
    Whether the world on disk is now the world as it is."""
    now = time.monotonic()
    if now - _SAVED["at"] < SAVE_FRESH_S:
        return True
    try:
        with Rcon(RCON_HOST, _rcon_password(), port=RCON_PORT, timeout=SAVE_WAIT_S) as r:
            reply = r.command("save-all flush")
    except Exception:  # noqa: BLE001 — the caller decides what an old save is worth
        log.debug("save-all before a block read did not answer")
        return False
    if re.search(r"unable to save|failed", reply or "", re.I):
        return False
    _SAVED["at"] = time.monotonic()
    return True


def fresh_read() -> None:
    """The next read from disk saves first: a look or an edit is about to
    read, and a save from a moment ago is older than the change just made
    (an edit's, or one sent over RCON) — read, it came back empty (#776)."""
    _SAVED["at"] = -1e12


def world_dir() -> Path:
    return MC_SERVER_DIR / _level_name()


_SIGHT: dict = {"sight": None}
SIGHT_WARN_S = 600


def _sight() -> "sight_mod.Sight":
    if _SIGHT["sight"] is None:
        _SIGHT["sight"] = sight_mod.Sight(lambda: MC_SERVER_DIR)
    return _SIGHT["sight"]


def _live_players() -> dict | None:
    """Everybody online as BRUH Sight sees them, in the collector's shape."""
    live = _sight().players()
    if live is None:
        return None
    return {name: sight_mod.live_info(p) for name, p in live.items()}


def _companion_reader(dimension: str, box: tuple):
    """The block states in a box, for a look and for a trusted edit's undo
    snapshot. From the running server when BRUH Sight answers — the world
    as it is this second, unsaved chunks and all. Otherwise the world is
    saved first, then read from its region files (mcmap). When it cannot be
    read, mcmap's `Unread` says which of the causes it was; never a guess."""
    live = _sight().blocks(dimension, box)
    if isinstance(live, dict) and isinstance(live.get("unread"), dict):
        u = live["unread"]
        chunk = u.get("chunk")
        return mcmap.Unread(str(u.get("code") or "unreadable"),
                            str(u.get("why") or "That area cannot be read."),
                            tuple(chunk) if isinstance(chunk, list) and len(chunk) == 2 else None)
    if isinstance(live, dict) and live and "error" not in live:
        return live
    if not save_world():
        # What is on disk is the last save, minutes old: a block placed since
        # reads as air. Said, never answered as if it were the world.
        return mcmap.Unread("unsaved", "The server did not finish saving the world in time, "
                            "so the saved files may be out of date. Try again in a moment.")
    region = mcmap.region_dir(world_dir(), dimension)
    try:
        return mcmap.box_states(region, *box, limit=None)
    except (OSError, ValueError) as exc:
        return mcmap.Unread("unreadable", f"The saved world could not be read ({exc}).")


def _server_version() -> str | None:
    meta = _read_json(MC_SERVER_DIR / ".server-meta.json", {})
    version = meta.get("version") if isinstance(meta, dict) else None
    if not version:
        version = _read_json(MC_PANEL_STATE / "stats.json", {}).get("version")
    return version


def _companion_modern() -> bool:
    return companion.modern_text(_server_version())


def _companion_item_syntax() -> str:
    return companion.item_syntax(_server_version())


# Whether brAIn is installed: its integration's services are on Core
# (`brain` among the service domains). Asked at most every BRAIN_CHECK_S; an
# unanswerable Core is "unknown", which shows the card only when brAIn has
# told this world who its companion is.
BRAIN_CHECK_S = 300
_BRAIN: dict = {"at": -1e12, "present": None}


def brain_present() -> bool | None:
    now = time.monotonic()
    if now - _BRAIN["at"] < BRAIN_CHECK_S:
        return _BRAIN["present"]
    try:
        answer = _core_api("GET", "/services", timeout=5)
    except Exception:  # noqa: BLE001 — Home Assistant restarting
        answer = None
    services = (answer or {}).get("result") if isinstance(answer, dict) else None
    if isinstance(services, list):
        present = any(isinstance(d, dict) and d.get("domain") == "brain" for d in services)
    else:
        present = None
    _BRAIN.update(at=now, present=present)
    return present


_COMPANION: dict = {"hands": None}


def _companion() -> "companion.Companion":
    hands = _COMPANION["hands"]
    col = _world()
    if hands is None or hands.col is not col:
        hands = companion.Companion(col, emit=_companion_emit, snapshot=_companion_snapshot,
                                    modern=_companion_modern, reader=_companion_reader,
                                    reading=fresh_read, menu=lambda p: _sight().choice(p),
                                    item_syntax=_companion_item_syntax)
        col.on_event = _on_world_event
        col.extra = lambda: {"companion": hands.brief(), "next_join": _next_join().list()}
        _COMPANION["hands"] = hands
    return hands


_ATLAS: dict = {"atlas": None, "pointer": None}


def _atlas_players() -> list[dict]:
    col = _world()
    return [{"name": n, "dimension": p.get("dimension"), "pos": p.get("pos")}
            for n, p in list(col.players.items()) if p.get("pos")]


def _atlas() -> "atlas_mod.Atlas":
    """The one atlas (made on first use; it indexes on the world thread)."""
    index = _ATLAS["atlas"]
    col = _world()
    if index is None:
        index = atlas_mod.Atlas(world_dir, col.data_dir, players=_atlas_players,
                                places=col.places)
        _ATLAS["atlas"] = index
    col.where = lambda dim, pos: index.here(dim, *pos)
    return index


def _pointer() -> "spyglass.Pointer":
    pointer = _ATLAS["pointer"]
    if pointer is None:
        index = _atlas()
        pointer = spyglass.Pointer(_world(), world_dir=world_dir, emit=_on_world_event,
                                   save=save_world, live=lambda name: _sight().player(name),
                                   here=lambda dim, x, y, z: index.here(dim, x, y, z))
        _ATLAS["pointer"] = pointer
    return pointer


def _action_id(request: web.Request) -> str:
    action_id = request.match_info["id"]
    if action_id != "last" and not _JOB_ID.match(action_id):
        raise web.HTTPNotFound(text=json.dumps({"error": "No such action."}),
                               content_type="application/json")
    return action_id


def companion_headline(status: dict, brain: bool | None, listening: dict) -> dict:
    """The card's one sentence: who the companion is and what it is doing, or
    why there is none. Why the server's log is not heard is the banner's to
    say (renderListening); the card says only what that does to a companion
    that is on."""
    ident = status.get("identity") or {}
    name = ident.get("name") or companion.DEFAULT_NAME
    if brain is False or (brain is None and not ident.get("by")):
        return {"code": "no_brain", "show": False,
                "text": "Install brAIn to have a companion play in the world."}
    if not ident.get("active"):
        return {"code": "off", "show": True,
                "text": f"{name} is off. Switch it on in brAIn, ⚙ › Minecraft."}
    if not listening.get("ok", True):
        return {"code": "deaf", "show": True, "text": (
            f"{name} cannot hear the game's chat." if listening.get("code") == "log_silent"
            else f"{name} may miss some of the game's chat.")}
    state = status.get("state")
    if state == "asking":
        q = status.get("open_question") or {}
        return {"code": "asking", "show": True, "text": (
            f"{name} is asking {q.get('person') or 'someone'} a question. They answer by "
            + {"menu": "tapping an item on their screen.",
               "chat": "typing its number in chat."}.get(q.get("shown"),
                                                         "standing on a picture."))}
    if state == "acting":
        return {"code": "acting", "show": True, "text": f"{name} is in the world now."}
    online = status.get("online") or []
    if not online:
        return {"code": "waiting", "show": True,
                "text": f"{name} is on, and waiting for someone to join the game."}
    return {"code": "ready", "show": True,
            "text": f"{name} is on. brAIn decides what it does; everything it did is below "
                    "and can be undone."}


async def api_companion(_: web.Request) -> web.Response:
    hands = _companion()
    status = await asyncio.to_thread(hands.status)
    brain = await asyncio.to_thread(brain_present)
    listening = await asyncio.to_thread(_world().listening)
    status["brain"] = brain
    status["listening"] = listening
    status["headline"] = companion_headline(status, brain, listening)
    return web.json_response(status)


def _companion_error(exc: Exception, status: int = 400) -> web.Response:
    return web.json_response({"error": str(exc)}, status=status)


async def api_companion_identity(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if "active" in body and not isinstance(body["active"], bool):
        return web.json_response({"error": "active is true or false."}, status=400)
    ident = await asyncio.to_thread(_companion().set_identity, body.get("name"),
                                    body.get("colour"), body.get("active"), body.get("by"),
                                    body.get("model"))
    _world().write()
    return web.json_response({"identity": ident})


async def api_companion_say(request: web.Request) -> web.Response:
    body = await _json_body(request)
    to = body.get("to") or "everyone"
    by = str(body.get("by") or "")
    later: dict = {}
    try:
        if body.get("next_join"):
            names = [nextjoin.player_name(n) for n in (to if isinstance(to, list) else [to])]
            to = [n for n in names if _playing(n)]
            kept = [await asyncio.to_thread(_wait_for_join, n, "message", body, by)
                    for n in names if n not in to]
            if kept:
                later = {"waiting": [item for item, _ in kept],
                         "note": " ".join(note for _, note in kept)}
            if not to:
                return web.json_response({"sent": [], "missing": [], **later})
        result = await asyncio.to_thread(
            _companion().say, to, body.get("message"),
            body.get("name"), body.get("colour"), bool(body.get("chime")), by)
    except (companion.CompanionError, nextjoin.NextJoinError) as exc:
        return _companion_error(exc)
    return web.json_response({**result, **later})


async def api_companion_appear(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        act = await asyncio.to_thread(
            _companion().appear, body.get("player"), body.get("seconds", 25),
            str(body.get("kind") or "visit"), body.get("name"), body.get("colour"),
            str(body.get("chime") or "full"), str(body.get("text") or ""),
            str(body.get("by") or ""))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    _world().write()
    return web.json_response({"action": act})


async def api_companion_ask(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        q = await asyncio.to_thread(
            _companion().ask, body.get("player"), body.get("question") or body.get("text"),
            body.get("options"), str(body.get("by") or ""), body.get("person"), body.get("name"))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    online = q["player"] in _world().sessions
    who = q.get("person") or q["player"]
    return web.json_response({"question": q, "note": (
        f"{who} is being asked now." if online else
        f"{who} is not on; the question waits for the next time they play.")}, status=201)


async def api_companion_build(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        act = await asyncio.to_thread(
            _companion().build, body.get("blocks"), body.get("player"), body.get("dimension"),
            body.get("title"), str(body.get("by") or ""), body.get("name"))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    _world().write()
    return web.json_response({"action": act, "note": (
        f"Built {len(act.get('cells') or [])} blocks. Undo with its id: {act['id']}.")})


async def api_companion_look(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        seen = await asyncio.to_thread(
            _companion().look, body.get("player"), body.get("x"), body.get("y"),
            body.get("z"), body.get("size"), body.get("dimension"))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    _focus_after_look(seen, body)
    return web.json_response(seen)


async def api_companion_edit(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        act = await asyncio.to_thread(
            _companion().edit, body.get("blocks"), body.get("fills"), body.get("player"),
            body.get("dimension"), body.get("title"), str(body.get("by") or ""),
            body.get("name"), body.get("shapes"), body.get("job"))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    _world().write()
    _focus_after_edit(act, body)
    note = f"Changed {act['changed']} blocks. Undo with its id: {act['id']}."
    if act.get("backup_note"):
        note += " " + act["backup_note"]
    return web.json_response({"action": {k: v for k, v in act.items() if k != "cells"},
                              "changed": act["changed"], "job": act.get("job"), "note": note})


async def api_companion_progress(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        result = await asyncio.to_thread(_companion().progress, body.get("to"), body.get("text"),
                                         body.get("percent"), body.get("colour"))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    return web.json_response(result)


async def api_companion_bar(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        result = await asyncio.to_thread(_companion().bar, body.get("player"), body.get("key"),
                                         body.get("text"), body.get("percent"),
                                         body.get("end") is True)
    except companion.CompanionError as exc:
        return _companion_error(exc)
    return web.json_response(result)


THOUGHT_STATES = ("thinking", "working", "done", "failed", "clear")


def _focus_after_look(seen: dict, body: dict) -> None:
    """A look is the companion studying the place it is about to change:
    its body goes there (the middle of the box, over the floor of it)."""
    box = seen.get("box") if isinstance(seen, dict) else None
    if not isinstance(box, dict):
        return
    try:
        focus = {"x": (int(box["x1"]) + int(box["x2"])) // 2, "y": int(box["y1"]) + 1,
                 "z": (int(box["z1"]) + int(box["z2"])) // 2,
                 "dimension": str(seen.get("dimension") or "minecraft:overworld")}
    except (KeyError, TypeError, ValueError):
        return
    _focus_after_edit({"focus": focus, "beside": seen.get("player")}, body)


def _focus_after_edit(act: dict, body: dict) -> None:
    """Tell BRUH Sight where the companion just worked, so its body hovers
    by the build (the job's line, or the player the edit was beside).
    Fails soft: no plugin, no body, nothing else changes."""
    focus = act.get("focus")
    if not isinstance(focus, dict):
        return
    payload = dict(focus)
    if act.get("job"):
        payload["key"] = str(act["job"])[:24]
    player = act.get("beside") or body.get("player")
    if isinstance(player, str) and re.fullmatch(r"[A-Za-z0-9_.*]{1,17}", player):
        payload["player"] = player
    try:
        _sight().focus(payload)
    except Exception:  # noqa: BLE001 — a body that does not move changes nothing
        pass


def companion_thought(body: dict) -> dict:
    """One step of what the companion is thinking, for one player, shown
    where it is not in the way: BRUH Sight's bubble over the companion's
    allay, which hovers by the work (everybody sees it) and its journal book.
    Without the plugin a step of real work falls back to the action bar and
    a bare "thinking" shows nothing — chat is never used for it."""
    player = str(body.get("player") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.*]{1,17}", player):
        raise companion.CompanionError("Name the player the thought is for.")
    state = str(body.get("state") or "working").lower()
    if state not in THOUGHT_STATES:
        raise companion.CompanionError("state is thinking, working, done, failed or clear.")
    text = " ".join(str(body.get("text") or "").split())[:160]
    payload = {"player": player, "state": state, "text": text,
               "key": re.sub(r"[^A-Za-z0-9_.:-]", "", str(body.get("key") or "talk"))[:24] or "talk"}
    for key in ("title", "name", "colour"):
        if body.get(key):
            payload[key] = " ".join(str(body[key]).split())[:32]
    if body.get("percent") not in (None, ""):
        try:
            payload["percent"] = max(0, min(100, int(round(float(body["percent"])))))
        except (TypeError, ValueError):
            raise companion.CompanionError("percent is a number from 0 to 100.") from None
    got = _sight().thought(payload)
    if isinstance(got, dict) and "error" not in got:
        return {"shown": bool(got.get("shown")), "via": "bubble"}
    now = time.monotonic()
    if now - _SIGHT.get("warned_at", -1e12) > SIGHT_WARN_S:
        # Once in a while in the log, so "nothing shows in the game" says why.
        _SIGHT["warned_at"] = now
        log.warning("The companion's thought bubble needs BRUH Sight, which is not answering "
                    "(%s). It runs on Paper and Purpur servers; check the server log for "
                    "BruhSight.", _sight().last_error or (got or {}).get("error") or "no answer")
    if state in ("thinking", "clear") or not text:
        return {"shown": False, "via": None}
    line = f"{payload['title']}: {text}" if payload.get("title") else text
    if state == "done":
        line = "✔ " + line
    elif state == "failed":
        line = "✘ " + line
    result = _companion().progress([player], line, payload.get("percent"), body.get("colour"))
    return {"shown": bool(result.get("sent")), "via": "action_bar"}


async def api_companion_thought(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        result = await asyncio.to_thread(companion_thought, body)
    except companion.CompanionError as exc:
        return _companion_error(exc)
    return web.json_response(result)


async def api_companion_journal(request: web.Request) -> web.Response:
    """The companion's journal for a player: a book that opens its whole
    stream of thought. Needs BRUH Sight; without it, says so."""
    body = await _json_body(request)
    player = str(body.get("player") or "").strip()
    name = " ".join(str(body.get("name") or "Thoughts").split())[:32]
    if not re.fullmatch(r"[A-Za-z0-9_.*]{1,17}", player):
        return _companion_error(companion.CompanionError("Name the player."))
    got = await asyncio.to_thread(_sight().give_journal, player, name)
    if not isinstance(got, dict) or "error" in got:
        return web.json_response({"given": False, "why": "The journal needs BRUH Sight, which "
                                  "runs on Paper and Purpur servers."})
    return web.json_response({"given": bool(got.get("given")), "why": got.get("why")})


async def api_companion_spyglass(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        result = await asyncio.to_thread(_companion().give_spyglass, body.get("player"),
                                         body.get("name"))
    except companion.CompanionError as exc:
        return _companion_error(exc)
    return web.json_response(result)


# Finished maps. One call may draw at most MAPS_MAX maps, and no more work
# than MAPS_WORK level-0 maps' worth (a level-s map reads 4**s times the
# columns), so it answers within a couple of minutes on a small machine.
MAPS_MAX = 36
MAPS_WORK = 256
_MAPS_LOCK = threading.Lock()


def _dimension_id(value: str | None) -> str:
    ns, path = mcmap._dimension_parts(str(value or "overworld"))
    return f"{ns}:{path}"


def _map_boxes(body: dict, dim: str) -> list[dict]:
    """[{name, box}] to draw: the area asked for, or the family's builds."""
    if body.get("builds") is True:
        col = _world()
        boxes = []
        for job in col.builds.list(limit=200):
            b = job.get("bounds")
            if b and job.get("status") in ("done", "building") \
                    and _dimension_id(b.get("dimension")) == dim:
                boxes.append({"name": str(job.get("title") or "a build"),
                              "box": {k: b[k] for k in ("x1", "z1", "x2", "z2")}})
        kept = _read_json(col.data_dir / "places.json", [])
        kept = kept.get("places") or [] if isinstance(kept, dict) else kept
        points = [p for p in kept if isinstance(p, dict) and p.get("name")
                  and p.get("name") != "spawn" and "x" in p and "z" in p
                  and _dimension_id(p.get("dimension")) == dim]
        boxes += _atlas().builds(dim, points=points)
        if not boxes:
            # Nothing named yet: every building the atlas has found.
            boxes = _atlas().builds(dim, everything=True)
        if not boxes:
            raise maps_mod.MapError(f"No builds are known in {dim} yet: name one (label_place) "
                                    "or ask for an area with x1, z1, x2 and z2.")
        return boxes
    try:
        x1, z1, x2, z2 = (int(round(float(body[k]))) for k in ("x1", "z1", "x2", "z2"))
    except (KeyError, TypeError, ValueError):
        raise maps_mod.MapError("Ask for builds: true, or an area with x1, z1, x2 and z2.") from None
    if max(abs(x1), abs(z1), abs(x2), abs(z2)) > 30_000_000:
        raise maps_mod.MapError("That area is outside the world.")
    return [{"name": " ".join(str(body.get("name") or "Map").split())[:24] or "Map",
             "box": {"x1": x1, "z1": z1, "x2": x2, "z2": z2}}]


def render_maps(body: dict) -> dict:
    """Draw the maps of an area or of the builds from the saved world and
    give them to a player (panel/maps.py). Raises MapError or CompanionError
    with the reason in words."""
    hands = _companion()
    player = hands._online(str(body.get("player") or ""))
    if not player:
        raise maps_mod.MapError(f"{body.get('player')} is not in the game right now.")
    try:
        scale = int(body.get("scale", 0))
    except (TypeError, ValueError):
        scale = -1
    if not 0 <= scale <= maps_mod.SCALE_MAX:
        raise maps_mod.MapError("scale is a map level from 0 (1 block a pixel) to 4.")
    here = (_world().players.get(player) or {}).get("dimension")
    dim = _dimension_id(body.get("dimension") or here or "overworld")
    wanted = _map_boxes(body, dim)
    cells = maps_mod.cells_for([(w["box"]["x1"], w["box"]["z1"], w["box"]["x2"], w["box"]["z2"])
                                for w in wanted], scale)
    if len(cells) > MAPS_MAX or len(cells) * 4 ** scale > MAPS_WORK:
        most = min(MAPS_MAX, MAPS_WORK // 4 ** scale)
        raise maps_mod.MapError(f"That is {len(cells)} level-{scale} maps; one call makes at most "
                                f"{most}. Ask for a larger scale or a smaller area.")
    world = world_dir()
    region = mcmap.region_dir(world, dim)
    if not region.is_dir():
        raise maps_mod.MapError(f"The world has no saved region files for {dim} yet.")
    try:
        version = int(mcmap.read_nbt_file(world / "level.dat")["Data"]["DataVersion"])
    except Exception:  # noqa: BLE001 — no level.dat, or one we cannot read
        raise maps_mod.MapError("The world's level.dat could not be read, so the maps "
                                "would not know which version to be.") from None
    store = maps_mod.maps_dir(world)
    fresh_read()
    save_world()
    # The map rows are named by the builds in them, west to east, north first.
    sheets = maps_mod.sheets(cells)
    made, blank, walls = [], [], []
    with _MAPS_LOCK:
        state_path = _world().data_dir / "maps.json"
        state = _read_json(state_path, {})
        last = state.get("last_id") if isinstance(state, dict) else 0
        store.folder.mkdir(parents=True, exist_ok=True)
        ids = iter(maps_mod.next_ids(store, len(cells), last or 0))
        for group in sheets:
            names = []
            for w in wanted:
                b = w["box"]
                touched = maps_mod.cells_for([(b["x1"], b["z1"], b["x2"], b["z2"])], scale)
                if any(c in group for c in touched) and w["name"] not in names:
                    names.append(w["name"])
            title = names[0] if names else "Map"
            if len(names) == 2:
                title = f"{names[0]} & {names[1]}"
            elif len(names) > 2:
                title = f"{names[0]} & {len(names) - 1} more"
            wall = {"name": title[:30], "frames": [], "_cells": group, "_drawn": set()}
            walls.append(wall)
            for cell in group:
                cx, cz = maps_mod.cell_centre(*cell, scale)
                colours, drawn = maps_mod.render(
                    region, cx, cz, scale, ceiling=dim == "minecraft:the_nether",
                    min_y=-64 if dim == "minecraft:overworld" else 0)
                label = maps_mod.frame_label(cell, group)
                x1, z1, x2, z2 = maps_mod.cell_box(*cell, scale)
                row = {"name": f"{title[:30]} {label}", "frame": label, "sheet": title,
                       "centre": {"x": cx, "z": cz},
                       "box": {"x1": x1, "z1": z1, "x2": x2, "z2": z2}}
                if not drawn:
                    blank.append(row)          # never generated: nothing to draw
                    continue
                map_id = next(ids)
                maps_mod.write_new(store.path(map_id), maps_mod.map_file_bytes(
                    colours, cx, cz, scale, dim, version))
                made.append({**row, "id": map_id, "drawn": round(drawn / 16384, 3)})
                wall["_drawn"].add(label)
                last = max(int(last or 0), map_id)
        if made:
            mcworld.atomic_write_json(state_path, {"last_id": last})
    if not made:
        raise maps_mod.MapError("Nothing there has been generated or saved yet, so there is "
                                "nothing to draw.")
    gave = hands.give_maps(player, [(m["id"], m["name"]) for m in made])
    if not gave["given"]:
        raise companion.CompanionError("The server would not give the maps: "
                                       + gave["failed"][0]["reply"])
    given = {g["id"] for g in gave["given"]}
    for wall in walls:
        group = wall.pop("_cells")
        drawn_here = wall.pop("_drawn")
        rows = sorted({r for _, r in group})
        cols = sorted({c for c, _ in group})
        wall["frames"] = [" ".join(lbl if lbl in drawn_here else "--" for lbl in (
            maps_mod.frame_label((c, r), group) for c in cols)) for r in rows]
    walls = [w for w in walls if any(lbl != "--" for row in w["frames"] for lbl in row.split())]
    return {"player": gave["player"], "scale": scale, "dimension": dim,
            "blocks_per_map": maps_mod.span(scale),
            "maps": [m for m in made if m["id"] in given],
            "not_given": gave["failed"], "not_generated": blank, "walls": walls,
            "how": "Hang each wall's maps in item frames as laid out in walls: rows north "
                   "(A) to south, columns west (1) to east; they meet edge to edge."}


async def api_render_maps(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        result = await asyncio.to_thread(render_maps, body)
    except (maps_mod.MapError, companion.CompanionError, atlas_mod.AtlasError) as exc:
        return _companion_error(exc)
    return web.json_response(result)


async def api_companion_job_undo(request: web.Request) -> web.Response:
    try:
        result = await asyncio.to_thread(_companion().undo_job, request.match_info["job"])
    except companion.CompanionError as exc:
        return _companion_error(exc)
    _world().write()
    return web.json_response(result)


def _atlas_fresh() -> "atlas_mod.Atlas":
    """The atlas after a save and a look at the region headers: it reads
    the saved world, which otherwise lags the game by an autosave."""
    index = _atlas()
    save_world()
    index.rescan()
    return index


async def api_atlas(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        index = await asyncio.to_thread(_atlas_fresh)
        result = await asyncio.to_thread(
            index.query, body.get("player"), body.get("x"), body.get("z"), body.get("y"),
            body.get("dimension"), body.get("radius"), body.get("query"))
    except atlas_mod.AtlasError as exc:
        return _companion_error(exc)
    return web.json_response(result)


async def api_atlas_room(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        index = await asyncio.to_thread(_atlas_fresh)
        result = await asyncio.to_thread(
            index.room, body.get("player"), body.get("room"), body.get("x"), body.get("y"),
            body.get("z"), body.get("dimension"))
    except atlas_mod.AtlasError as exc:
        return _companion_error(exc)
    return web.json_response(result)


async def api_atlas_label(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        result = await asyncio.to_thread(
            _atlas().label, body.get("name"), body.get("by"), body.get("room"),
            body.get("building"), body.get("x"), body.get("y"), body.get("z"),
            body.get("dimension"))
    except atlas_mod.AtlasError as exc:
        return _companion_error(exc)
    return web.json_response(result)


async def api_companion_undo(request: web.Request) -> web.Response:
    action_id = _action_id(request)
    hands = _companion()
    try:
        if action_id == "last":
            result = await asyncio.to_thread(hands.undo_last)
            if result is None:
                return web.json_response({"error": "There is nothing left to undo."},
                                         status=404)
        else:
            result = await asyncio.to_thread(hands.undo, action_id)
    except KeyError:
        return web.json_response({"error": "No such action."}, status=404)
    except companion.CompanionError as exc:
        return _companion_error(exc)
    _world().write()
    return web.json_response(result)


async def api_companion_zone_save(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        zone = await asyncio.to_thread(_companion().zones.save, body)
    except companion.CompanionError as exc:
        return _companion_error(exc)
    return web.json_response({"zone": zone, "zones": _companion().zones.list()})


async def api_companion_zone_delete(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    if not await asyncio.to_thread(_companion().zones.delete, name):
        return web.json_response({"error": "No such place."}, status=404)
    return web.json_response({"zones": _companion().zones.list()})


async def api_companion_legacy(_: web.Request) -> web.Response:
    """What the 1.17.7 engine knew about this world, for brAIn to keep once
    (`companion_legacy`); `{"legacy": null}` when there is none."""
    return web.json_response({"legacy": await asyncio.to_thread(_companion().legacy_state),
                              "world": _world().level_name()})


async def api_companion_legacy_retire(_: web.Request) -> web.Response:
    moved = await asyncio.to_thread(_companion().retire_legacy)
    return web.json_response({"retired": moved})


# ---------------------------------------------------------------------------
# The release notes (#594): the header's "v1.17.8 · changelog" opens these in
# the panel, newest release first, from the CHANGELOG.md in the image.
# ---------------------------------------------------------------------------
CHANGELOG_PATH = Path(os.environ.get("MC_CHANGELOG", "/opt/bruh-mc/CHANGELOG.md"))
CHANGELOG_MAX = 400_000


def changelog_releases(text: str, limit: int = 40) -> list[dict]:
    """`## x.y.z` sections, newest first whatever order the file is in."""
    releases: list[dict] = []
    current = None
    for line in str(text or "").splitlines():
        m = re.match(r"^##\s+\[?v?(\d+(?:\.\d+){1,3})\]?\s*(?:[-–—]\s*(.*))?$", line)
        if m:
            current = {"version": m.group(1), "date": (m.group(2) or "").strip()[:40],
                       "body": []}
            releases.append(current)
        elif current is not None:
            current["body"].append(line)
    for r in releases:
        r["body"] = "\n".join(r["body"]).strip()
    releases.sort(key=lambda r: tuple(int(n) for n in r["version"].split(".")), reverse=True)
    return releases[:limit]


async def api_changelog(_: web.Request) -> web.Response:
    try:
        raw = await asyncio.to_thread(CHANGELOG_PATH.read_text, encoding="utf-8")
    except OSError:
        return web.json_response({"error": "The changelog is not in this image.",
                                  "version": ADDON_VERSION, "releases": []}, status=404)
    return web.json_response({"version": ADDON_VERSION,
                              "releases": changelog_releases(raw[:CHANGELOG_MAX])})

# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------
def build_app() -> web.Application:
    # The gate goes on first so it sees every request, including static
    # assets — the panel's own JS is not something the LAN needs either.
    app = web.Application(middlewares=[_lan_gate])

    # Liveness for the watchdog; public by design (see _PUBLIC_PREFIXES).
    app.router.add_get("/api/health", api_health)

    # Static
    app.router.add_get("/", index)
    app.router.add_get("/favicon.ico", favicon)
    app.router.add_get("/favicon.svg", favicon)
    app.router.add_static("/static/", path=str(STATIC), name="static")
    async def _send_style(_: web.Request) -> web.Response:
        return web.FileResponse(STATIC / "style.css")
    async def _send_app(_: web.Request) -> web.Response:
        return web.FileResponse(STATIC / "app.js")
    async def _send_software(_: web.Request) -> web.Response:
        return web.FileResponse(STATIC / "software.js")
    app.router.add_get("/style.css", _send_style)
    app.router.add_get("/app.js", _send_app)
    app.router.add_get("/software.js", _send_software)

    # API
    app.router.add_get("/api/status", api_status)
    app.router.add_get("/api/players", api_players)
    app.router.add_post("/api/next-join", api_next_join_add)
    app.router.add_delete("/api/next-join/{id}", api_next_join_cancel)
    app.router.add_get("/api/properties", api_properties_get)
    app.router.add_post("/api/properties", api_properties_post)
    app.router.add_get("/api/recommend", api_recommend_get)
    app.router.add_post("/api/recommend/apply", api_recommend_apply)
    app.router.add_post("/api/command", api_command)
    app.router.add_get("/api/scripts", api_scripts_list)
    app.router.add_post("/api/scripts", api_scripts_write)
    app.router.add_delete("/api/scripts/{kind}/{name}", api_scripts_remove)
    app.router.add_post("/api/say", api_say)
    app.router.add_post("/api/player/{name}/{action}", api_player_action)
    app.router.add_post("/api/restart", api_restart)
    app.router.add_post("/api/stop", api_stop)
    app.router.add_post("/api/backup", api_backup)
    app.router.add_get("/api/backups", api_backups_list)
    app.router.add_post("/api/restore/{ref}", api_restore)
    app.router.add_get("/api/logs/tail", api_logs_sse)
    app.router.add_post("/api/server/update", api_server_update)
    app.router.add_get("/api/plugins", api_plugin_list)
    app.router.add_post("/api/plugins", api_plugin_install)
    # Switchable server profiles
    app.router.add_get("/api/worlds", api_worlds_list)
    app.router.add_post("/api/worlds", api_worlds_create)
    app.router.add_post("/api/worlds/import", api_worlds_import)
    app.router.add_get("/api/worlds/{name}/export", api_worlds_export)
    app.router.add_post("/api/worlds/{name}/switch", api_worlds_switch)
    app.router.add_post("/api/worlds/{name}/rename", api_worlds_rename)
    app.router.add_delete("/api/worlds/{name}", api_worlds_delete)
    # Curated / featured worlds (one-click installs, e.g. Drehmal)
    app.router.add_get("/api/curated-worlds", api_curated_list)
    app.router.add_get("/api/curated-worlds/install-status", api_curated_install_status)
    app.router.add_post("/api/curated-worlds/{id}/install", api_curated_install)
    # First-run wizard
    app.router.add_post("/api/setup", api_setup)
    # Resource-pack hosting (manage via authenticated panel endpoints,
    # serve to clients via a public path on the same port).
    app.router.add_get("/api/resource-packs", api_resource_packs_list)
    app.router.add_post("/api/resource-packs", api_resource_pack_upload)
    app.router.add_delete("/api/resource-packs/{name}", api_resource_pack_delete)
    app.router.add_post("/api/resource-packs/{name}/apply", api_resource_pack_apply)
    app.router.add_get("/pack/{name}", serve_pack)

    # Add-on browser
    app.router.add_get("/api/addons", api_addons)
    app.router.add_get("/api/addons/search", api_addons_search)
    app.router.add_get("/api/addons/updates", api_addons_updates)
    app.router.add_post("/api/addons/install", api_addons_install)
    app.router.add_get("/api/server/software", api_server_software)
    app.router.add_post("/api/server/software/update", api_server_software_update)
    app.router.add_post("/api/addons/remove-file", api_addons_remove_file)
    app.router.add_post("/api/addons/use-pack", api_addons_use_pack)
    app.router.add_post("/api/addons/turn", api_addons_turn)
    app.router.add_delete("/api/addons/{id}", api_addons_remove)

    # The world-activity layer and the build log (mcworld.py)
    app.router.add_get("/api/world", api_world)
    app.router.add_get("/api/world/journal", api_world_journal)
    app.router.add_get("/api/builds", api_builds_list)
    app.router.add_post("/api/builds", api_builds_create)
    app.router.add_get("/api/builds/{id}", api_builds_get)
    app.router.add_patch("/api/builds/{id}", api_builds_update)
    app.router.add_post("/api/builds/{id}", api_builds_update)
    app.router.add_delete("/api/builds/{id}", api_builds_delete)
    app.router.add_post("/api/builds/{id}/render", api_builds_render)
    app.router.add_post("/api/world/rename", api_world_rename)
    # The companion's hands (companion.py): mechanics a companion drives
    app.router.add_get("/api/companion", api_companion)
    app.router.add_post("/api/companion/identity", api_companion_identity)
    app.router.add_post("/api/companion/say", api_companion_say)
    app.router.add_post("/api/companion/appear", api_companion_appear)
    app.router.add_post("/api/companion/ask", api_companion_ask)
    app.router.add_post("/api/companion/build", api_companion_build)
    app.router.add_post("/api/companion/look", api_companion_look)
    app.router.add_post("/api/companion/edit", api_companion_edit)
    app.router.add_post("/api/companion/actions/{id}/undo", api_companion_undo)
    app.router.add_post("/api/companion/jobs/{job}/undo", api_companion_job_undo)
    app.router.add_post("/api/companion/progress", api_companion_progress)
    app.router.add_post("/api/companion/bar", api_companion_bar)
    app.router.add_post("/api/maps/render", api_render_maps)
    app.router.add_post("/api/companion/spyglass", api_companion_spyglass)
    app.router.add_post("/api/companion/thought", api_companion_thought)
    app.router.add_post("/api/companion/journal", api_companion_journal)
    app.router.add_post("/api/atlas", api_atlas)
    app.router.add_post("/api/atlas/room", api_atlas_room)
    app.router.add_post("/api/atlas/labels", api_atlas_label)
    app.router.add_post("/api/companion/zones", api_companion_zone_save)
    app.router.add_delete("/api/companion/zones/{name}", api_companion_zone_delete)
    app.router.add_get("/api/companion/legacy", api_companion_legacy)
    app.router.add_post("/api/companion/legacy/retire", api_companion_legacy_retire)
    # The release notes, for the header's version link (#594)
    app.router.add_get("/api/changelog", api_changelog)
    return app


def main() -> None:
    # access_log is off, so without this the gate's refusals would go
    # nowhere — and "the panel does nothing when I open it by IP" is
    # exactly the case that needs a line in the add-on log.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    MC_PANEL_STATE.mkdir(parents=True, exist_ok=True)
    app = build_app()
    app.on_startup.append(_start_world_watch)
    app.on_cleanup.append(_stop_world_watch)
    web.run_app(app, host=BIND_HOST, port=BIND_PORT, access_log=None)


if __name__ == "__main__":
    main()
