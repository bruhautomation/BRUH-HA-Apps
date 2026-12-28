#!/usr/bin/env python3
"""
BRight ingress panel — aiohttp API + static asset server.

Routes
------
GET  /                      — panel HTML
GET  /style.css, /songs.js, /app.js — static assets
GET  /favicon.svg           — the BRight tile
GET  /api/health            — liveness, polled by run.sh over loopback
GET  /api/status            — version + options snapshot for the UI

Runs as the `bright` user on 0.0.0.0, on the port `panel_port.resolve()`
answers with — the Supervisor assigns it (config.yaml asks with
`ingress_port: 0`) because on a host-network add-on a port written into a
manifest is a port somebody else's box may already own. The HA Supervisor
proxies the ingress URL into /api/hassio_ingress/<token>/...; we therefore
use only relative links in the HTML and let aiohttp serve at /.

Why 0.0.0.0 is not the same as "public"
---------------------------------------
This add-on sets `host_network: true` (LIFX discovery is a UDP broadcast,
and cue latency is the product), so binding 0.0.0.0 puts this server
on the *host's* network — reachable from every device on the LAN, with no
Home Assistant login in front of it. Ingress is a proxy, not a gate: it
authenticates its own callers and has no say over anyone who types the IP
directly. That is the exposure Home Assistant documented in
GHSA-gh5m-4m97-c95h, and it is why the `_lan_gate` middleware below allows
the Supervisor (ingress) and loopback everything, the other apps on the
Supervisor's network a read, and nobody else anything. Nothing at all
is public: `/api/health` used to be, for the Supervisor watchdog polling it
from off-network, and that watchdog is gone (config.yaml says why). The
health poll that replaced it runs inside this container, over loopback,
which the gate already trusts.
"""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import logging
import math
import os
import random
import re
import sys
import time
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).resolve().parent
# APPENDED, not inserted at 0: running as a script already puts this
# directory first, and the append only serves spec-loaded imports (the
# tests). At the front it would shadow the brAIn panel's same-named
# modules for every test that imports `server` after this file loads.
if str(HERE) not in sys.path:
    sys.path.append(str(HERE))

import atomic_write  # noqa: E402
import ha_client  # noqa: E402
import ha_ws  # noqa: E402
import media_source  # noqa: E402
import jobs  # noqa: E402
import panel_port  # noqa: E402
import playback_check  # noqa: E402
from analyzer import decode, features, library, pipeline  # noqa: E402
from calibrate import correlate, reference  # noqa: E402
from lifx import engine as lifx_engine  # noqa: E402
from director import build as director_build  # noqa: E402
from director import room  # noqa: E402
from director import claude_director  # noqa: E402
from director import choreographer  # noqa: E402
from director import compiler  # noqa: E402
from director import palettes as director_palettes  # noqa: E402
from director import preview as director_preview  # noqa: E402
from director.compiler import CompileError  # noqa: E402
import director_check  # noqa: E402
from playback import autosync  # noqa: E402
from playback import conductor as conductor_mod  # noqa: E402
from playback import live as live_mod  # noqa: E402
from director import effects as fx  # noqa: E402
from stores import calibration as calibration_store  # noqa: E402
from stores import effect_presets  # noqa: E402
from stores import folders as folders_store  # noqa: E402
from stores import plays as plays_store  # noqa: E402
from stores import light_map  # noqa: E402
from stores import parties as parties_store  # noqa: E402

STATIC = HERE
DATA_DIR = Path(os.environ.get("BRIGHT_STATE", "/data"))
ENV_FILE = Path(os.environ.get("BRIGHT_ENV_FILE", "/data/.bright_env"))
# The Supervisor's own copy of the add-on's options. Read directly for the
# one option that is a LIST — see `_additional_music_folders`.
OPTIONS_FILE = Path(os.environ.get("BRIGHT_OPTIONS", "/data/options.json"))
# Home Assistant's media folder, as this container sees it. Everything the
# add-on hands a media player has to live under it — the folders it scans
# for music, and the calibration click track it writes.
MEDIA_DIR = Path(os.environ.get("BRIGHT_MEDIA", "/media"))
# The one directory Home Assistant Core and this add-on can both see.
# /data is ours alone, so anything Core needs is mirrored here — derived,
# never read back.
SHARED_DIR = Path(os.environ.get("BRIGHT_SHARED", "/config/.bright"))
ADDON_VERSION = os.environ.get("ADDON_VERSION", "dev")
SUPERVISOR_API_URL = os.environ.get("SUPERVISOR_API_URL", "http://supervisor")
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")

BIND_HOST = "0.0.0.0"
# Resolved in main(), not here: importing this module (the tests do) must
# never reach for the Supervisor, and the answer is the same either way.

log = logging.getLogger("bright.panel")


# ---------------------------------------------------------------------------
# LAN gate — who is allowed to reach the panel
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

# Paths that answer anyone — deliberately none. A prefix belongs here only
# for a caller that cannot come from the Supervisor's networks or loopback,
# and since the port became the Supervisor's to assign there is no such
# caller left: run.sh polls /api/health on 127.0.0.1.
_PUBLIC_PREFIXES: tuple[str, ...] = ()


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
    return (request.method in ("GET", "HEAD")
            # The pads' socket is a GET that plays lights.
            and request.path != "/api/live/ws"
            and _in(host, _READER_NETWORKS))


def _for_log(value: str, limit: int = 256) -> str:
    """Flatten caller-supplied text to a single bounded log line.

    aiohttp hands us the path percent-decoded, so `%0a` arrives as a real
    newline and a caller could otherwise write its own lines into the log.
    Spelled out as `replace` calls rather than anything cleverer because
    the line break is the whole point, and each one is worth seeing named
    here (same reasoning as the Minecraft panel's copy of this).
    """
    return (str(value)
            .replace("\r\n", " ").replace("\n", " ")
            .replace("\r", " ").replace("\t", " ")[:limit])


@web.middleware
async def _lan_gate(request: web.Request, handler):
    """Refuse requests that did not come through the Supervisor."""
    if any(request.path.startswith(p) for p in _PUBLIC_PREFIXES):
        return await handler(request)

    host = _peer_ip(request)
    if _is_trusted(host) or _may_read(request, host):
        return await handler(request)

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
# Options snapshot
# ---------------------------------------------------------------------------
def _options_from_env() -> dict:
    """The options run.sh exported, read back from /data/.bright_env.

    The env file is the one route an add-on option has into a process
    started under with-contenv; the panel inherits the exports directly but
    reads the file so a restarted panel and a fresh one agree.
    """
    options = {
        "music_folder": os.environ.get("BRIGHT_MUSIC_FOLDER", "/media/music"),
        "director_mode": os.environ.get("BRIGHT_DIRECTOR_MODE", "auto"),
        "log_level": os.environ.get("BRIGHT_LOG_LEVEL", "info"),
    }
    try:
        for line in ENV_FILE.read_text().splitlines():
            if not line.startswith("export BRIGHT_"):
                continue
            key, _, raw = line[len("export "):].partition("=")
            value = raw.strip().strip("'")
            name = key[len("BRIGHT_"):].lower()
            if name in options:
                options[name] = value
    except OSError:
        # No env file yet (fresh install, or a dev checkout with no
        # run.sh) — the environment-variable defaults above already
        # answer, so a missing file costs nothing.
        pass
    return options


def _under_media(raw: str) -> Path | None:
    """`raw` as a folder inside /media, or None if it is not one.

    The confinement is not only about what the panel may read. A track BRight
    can see but Home Assistant cannot serve is a track that analyzes
    perfectly and then never plays: `conductor.media_content_id_for` builds a
    `media-source://media_source/local/…` URI, and that URI only exists for
    files under the media folder Core shares. A folder outside it would fill
    the Library tab with tracks whose every show ends in "no media id".

    Both spellings are accepted, because both are what people type: an
    absolute `/media/parties`, and a bare `parties` meaning the same thing.

    The path is then rebuilt **one component at a time** rather than
    normalised after the fact. Normalising and checking the prefix is the
    usual recipe and it is a check bolted onto a string that already said
    something else; joining validated components onto MEDIA_DIR cannot
    express an escape in the first place, which is a different and better
    kind of guarantee. A component may be any name a filesystem allows
    except the two that mean "somewhere else" — `.` is dropped, `..` is
    refused, and a separator cannot survive the split.

    Symlinks are deliberately followed: `/media/music` pointing at a NAS
    mount is a setup people really have, and anyone able to plant a symlink
    inside Home Assistant's media folder has the filesystem already.
    """
    text = str(raw).strip()
    if not text:
        return None
    base = str(MEDIA_DIR)
    if text == base:
        return MEDIA_DIR
    if text.startswith(base + os.sep):
        text = text[len(base) + 1:]
    else:
        text = text.lstrip("/").removeprefix("media/")
    folder = MEDIA_DIR
    for part in text.split("/"):
        if part in ("", "."):
            continue
        if part == ".." or "\0" in part:
            return None
        folder = folder / part
    # The walk above cannot express an escape; this says so in the form a
    # scanner reads as a barrier. normpath touches nothing on disk, so a
    # symlinked /media/music is still followed exactly as before.
    flat = os.path.normpath(str(folder))
    if flat == base:
        return MEDIA_DIR
    if not flat.startswith(base + os.sep):
        return None
    return Path(flat)


def _additional_music_folders() -> list[Path]:
    """The `additional_music_folders` option, from the Supervisor's own file.

    Every other option rides /data/.bright_env, because that file is the only
    route an option has into a process started under `with-contenv`. A LIST
    cannot ride it: packing several paths into one shell string needs a
    separator, and every separator is a character a path may legally contain
    — `/media/best of 80s:90s` is a folder somebody has. The panel is not a
    with-contenv child (run.sh starts it directly), so it reads the typed
    value from the file the Supervisor wrote, and nothing else reads this
    option at all — one reader, no separator, no second answer.

    Anything unreadable answers "no extra folders", never an exception: the
    music folder on its own is a working add-on.
    """
    try:
        options = json.loads(OPTIONS_FILE.read_text())
    except (OSError, ValueError):
        return []
    raw = options.get("additional_music_folders") if isinstance(options, dict) else None
    if not isinstance(raw, list):
        return []
    folders = []
    for item in raw:
        if not isinstance(item, str):
            continue
        folder = _under_media(item)
        if folder is not None:
            folders.append(folder)
    return folders


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------
async def h_health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "uptime_s": int(time.monotonic() - _STARTED)})


async def h_status(request: web.Request) -> web.Response:
    return web.json_response({
        "version": ADDON_VERSION,
        "options": {
            **_options_from_env(),
            "additional_music_folders": [str(f) for f in _additional_music_folders()],
        },
    })


def _render_index_html() -> str:
    html = (STATIC / "index.html").read_text()
    return html.replace("__VERSION__", ADDON_VERSION)


async def h_index(request: web.Request) -> web.Response:
    return web.Response(
        text=_render_index_html(),
        content_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# Lab — the feasibility gate: real latency numbers from the real house
# ---------------------------------------------------------------------------
ENGINE = lifx_engine.LifxEngine()
HA_PROBES_FILE = DATA_DIR / "cache" / "ha-latency.json"


# Wire data becomes filenames (calibration profiles) and service payloads,
# so entity ids are validated to HA's own shape at the boundary — not
# best-effort-sanitized later.
_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


def _entity(body: dict, key: str = "media_player",
            domain: str | None = "media_player") -> str | None:
    value = str(body.get(key, ""))
    if not _ENTITY_RE.fullmatch(value):
        return None
    if domain and not value.startswith(f"{domain}."):
        return None
    return value


def _number(body: dict, key: str, default: float, low: float,
            high: float) -> float:
    """One number off the wire, clamped, never an exception.

    `int(body.get("count", 20) or 20)` reads fine and answers a bare HTTP
    500 for `{"count": "lots"}` — a traceback in the log about a value the
    panel is allowed to refuse in a sentence. Clamping rather than
    rejecting, because every caller here has a range where any answer is
    fine and the edges are the answer.
    """
    raw = body.get(key, default)
    try:
        value = float(raw if raw not in (None, "") else default)
    except (TypeError, ValueError):
        value = float(default)
    if math.isnan(value):
        value = float(default)
    return min(high, max(low, value))


async def _json_body(request: web.Request) -> dict:
    try:
        body = await request.json()
        return body if isinstance(body, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


async def h_lifx_devices(request: web.Request) -> web.Response:
    return web.json_response(
        {"devices": sorted(ENGINE.devices.values(),
                           key=lambda d: d.get("label") or d["serial"])})


async def h_lifx_discover(request: web.Request) -> web.Response:
    devices = await ENGINE.discover()
    return web.json_response({"devices": devices})


async def h_lifx_probe(request: web.Request) -> web.Response:
    body = await _json_body(request)
    serial = str(body.get("serial", ""))
    count = int(_number(body, "count", 20, 5, 100))
    if serial not in ENGINE.devices:
        return web.json_response({"error": "unknown device; discover first"},
                                 status=404)
    stats = await ENGINE.echo_probe(serial, count=count)
    return web.json_response(stats)


async def h_lifx_rate_test(request: web.Request) -> web.Response:
    body = await _json_body(request)
    serial = str(body.get("serial", ""))
    if serial not in ENGINE.devices:
        return web.json_response({"error": "unknown device; discover first"},
                                 status=404)
    job = jobs.start(f"rate-test:{serial}",
                     lambda: ENGINE.rate_ramp(serial))
    status = 409 if job.get("already") else 202
    return web.json_response({"job": job["id"]}, status=status)


async def h_lifx_waveform_demo(request: web.Request) -> web.Response:
    body = await _json_body(request)
    serial = str(body.get("serial", ""))
    if serial not in ENGINE.devices:
        return web.json_response({"error": "unknown device; discover first"},
                                 status=404)
    result = await ENGINE.waveform_demo(
        serial,
        bpm=_number(body, "bpm", 120, 30, 300),
        seconds=_number(body, "seconds", 10, 2, 60),
        hue_deg=_number(body, "hue_deg", 200, -3600, 3600) % 360.0,
    )
    return web.json_response(result)


async def h_ha_entities(request: web.Request) -> web.Response:
    domain = request.query.get("domain", "") or None
    states, error = await ha_client.async_states_or_error(domain)
    if error:
        # An empty picker is what this used to be, and it reads as "you own
        # no speakers" rather than "I could not ask Home Assistant".
        return web.json_response(
            {"error": f"could not read entities from Home Assistant: {error}",
             "entities": []},
            status=502)
    entities = [
        {
            "entity_id": s.get("entity_id"),
            "state": s.get("state"),
            "name": (s.get("attributes") or {}).get("friendly_name")
                    or s.get("entity_id"),
        }
        for s in states
    ]
    return web.json_response({"entities": entities})


async def h_ha_latency_probe(request: web.Request) -> web.Response:
    body = await _json_body(request)
    entity_id = _entity(body, key="entity_id", domain=None)
    if entity_id is None:
        return web.json_response({"error": "entity_id required"}, status=400)
    rounds = int(_number(body, "rounds", 6, 2, 20))

    async def _run():
        result = await ha_client.async_latency_probe(entity_id, rounds)
        # The report survives restarts: cue lead times are compiled from it.
        try:
            stored = json.loads(HA_PROBES_FILE.read_text())
        except (OSError, ValueError):
            # No file yet, or an unreadable one. Either way this probe is
            # the first entry rather than an addition to what was there.
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        stored[entity_id] = {**result, "measured_at": time.time()}
        try:
            atomic_write.write_json(HA_PROBES_FILE, stored, indent=2)
        except OSError:
            log.warning("could not persist HA latency probe result")
        return result

    job = jobs.start(f"ha-probe:{entity_id}", _run)
    status = 409 if job.get("already") else 202
    return web.json_response({"job": job["id"]}, status=status)


async def h_job(request: web.Request) -> web.Response:
    job = jobs.get(request.match_info["job_id"])
    if job is None:
        return web.json_response({"error": "unknown job"}, status=404)
    return web.json_response(job)


async def h_lab_report(request: web.Request) -> web.Response:
    """Everything the Lab has measured, in one read."""
    try:
        ha_probes = json.loads(HA_PROBES_FILE.read_text())
    except (OSError, ValueError):
        ha_probes = {}
    return web.json_response({
        "lifx": lifx_engine.stats_for_report(ENGINE.devices),
        "ha_service_calls": ha_probes,
        "generated_at": time.time(),
    })


# ---------------------------------------------------------------------------
# Library — the music folder, analyzed ahead of the party
# ---------------------------------------------------------------------------
def _music_folder() -> Path:
    """The main folder — the one option every install has set."""
    return Path(_options_from_env()["music_folder"])


def _picked_music_folders() -> list[Path]:
    """The folders someone ticked in the Library tab.

    Stored relative to /media (the store says why), and re-checked against
    /media on the way out rather than trusted: the file outlives the panel
    that wrote it, and a path is only ever as good as the last thing that
    validated it.
    """
    picked = []
    for relative in folders_store.load():
        folder = _under_media(relative)
        if folder is not None:
            picked.append(folder)
    return picked


def _music_folders() -> list[Path]:
    """Everywhere BRight looks for music: the music folder, then the options'
    extras, then anything ticked in the panel.

    Ordered and de-duplicated by path, so naming a folder twice costs
    nothing. Overlap costs nothing either — the scan de-duplicates by track
    hash, which is what makes a folder nested inside another one harmless.

    Two sources, one list, and neither is a second answer: the options are
    configuration that survives a reinstall, the store is what somebody
    ticked without editing YAML.
    """
    folders = [_music_folder()]
    for folder in _additional_music_folders() + _picked_music_folders():
        if folder not in folders:
            folders.append(folder)
    return folders


def _folder_listing(folder: Path) -> dict:
    """One level of /media, as folders with a hint of what is in them.

    The count is the audio files *directly* inside — not a recursive scan,
    which on a real library is thousands of stat calls for a number nobody
    asked for. It is there to answer "is this the folder I meant", so it
    says `12+` rather than pretending to be a total.
    """
    picked = set(folders_store.load())
    scanned = {str(f) for f in _music_folders()}
    entries = []
    try:
        children = sorted(folder.iterdir(), key=lambda c: c.name.lower())
    except OSError as exc:
        return {"error": f"cannot read {folder}: {exc}"}
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        try:
            audio = sum(1 for f in child.iterdir()
                        if f.is_file()
                        and f.suffix.lower() in library.AUDIO_EXTENSIONS)
        except OSError:
            audio = 0
        relative = str(child.relative_to(MEDIA_DIR))
        entries.append({
            "name": child.name,
            "path": relative,
            "audio_files": audio,
            # `picked` is this folder exactly; `scanned` covers a parent
            # already being scanned, which is why a tick can be redundant.
            "picked": relative in picked,
            "scanned": str(child) in scanned,
        })
    return {"folders": entries}


def _browse_media(raw: str) -> Path | None:
    """A folder to open, found by walking real directory entries.

    Browsing turns something typed into a directory to list, which is the
    exact shape a path traversal is written for — and checking the string
    and hoping is the answer everybody writes. This matches each component
    against what `iterdir` actually reports instead, so the path that comes
    out is built from directory entries rather than from the request, and a
    name that is not there is simply not found. `_under_media` still runs
    first, because "that is not a path inside /media" and "there is no such
    folder" are different answers and the caller sends different statuses.
    """
    confined = _under_media(raw) if str(raw).strip() else MEDIA_DIR
    if confined is None:
        return None
    folder = MEDIA_DIR
    for wanted in confined.relative_to(MEDIA_DIR).parts:
        try:
            match = next((child for child in folder.iterdir()
                          if child.is_dir() and child.name == wanted), None)
        except OSError:
            return None
        if match is None:
            return None
        folder = match
    return folder


async def h_media_tree(request: web.Request) -> web.Response:
    """Browse /media so folders can be picked instead of typed.

    The filesystem, not Home Assistant's media browser: this list has to be
    folders BRight can *read* (the analyzer opens the files), and /media is
    exactly the set it can. What Core will serve from them is a different
    question, and `/api/playback/check` is the one that asks it.
    """
    raw = request.query.get("path", "")
    if raw and _under_media(raw) is None:
        return web.json_response({"error": "folder must live under /media"},
                                 status=400)
    folder = await asyncio.to_thread(_browse_media, raw)
    if folder is None:
        return web.json_response({"error": "no such folder under /media"},
                                 status=404)
    listing = await asyncio.to_thread(_folder_listing, folder)
    if listing.get("error"):
        return web.json_response(listing, status=500)
    here = "" if folder == MEDIA_DIR else str(folder.relative_to(MEDIA_DIR))
    parent = None
    if here:
        parent = str(Path(here).parent) if str(Path(here).parent) != "." else ""
    return web.json_response({
        "path": here,
        "parent": parent,
        "root": str(MEDIA_DIR),
        "folders": listing["folders"],
        "scanning": [str(f) for f in _music_folders()],
    })


async def h_media_folder(request: web.Request) -> web.Response:
    """Tick or untick a folder for scanning."""
    body = await _json_body(request)
    raw = str(body.get("path", "") or "")
    confined = _under_media(raw)
    if confined is None or confined == MEDIA_DIR:
        return web.json_response(
            {"error": "pick a folder inside /media"}, status=400)
    # Found by walking, not by trusting: what gets stored is a path built
    # from directory entries, and a folder that is not there cannot be
    # ticked in the first place.
    if body.get("add"):
        folder = await asyncio.to_thread(_browse_media, raw)
    else:
        # Taking a folder OFF the list must work for a folder that is no
        # longer there — a missing folder is exactly the one somebody
        # wants gone, and it cannot be found by walking to it.
        folder = confined
    if folder is None or folder == MEDIA_DIR:
        return web.json_response(
            {"error": f"no such folder under /media: {raw}"}, status=404)
    relative = str(folder.relative_to(MEDIA_DIR))
    try:
        if body.get("add"):
            folders_store.add(relative)
        else:
            folders_store.remove(relative)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    return web.json_response({"scanning": [str(f) for f in _music_folders()],
                              "picked": folders_store.load()})


def _folder_source(folder: Path, main: Path) -> str:
    """Where a folder in the list came from, so the panel can say whether
    Remove is the right answer: `main` and `option` are add-on configuration
    (edited in Settings, not here), `picked` is the panel's own list."""
    if folder == main:
        return "main"
    if folder in _additional_music_folders():
        return "option"
    return "picked"


# Which track each analyze job was started for (None: the whole library),
# so the Library can say what is running while its buttons wait.
_ANALYZE_TRACK: dict[str, str | None] = {}


def _analyze_running() -> dict | None:
    live = jobs.running("analyze-folder")
    if live is None:
        return None
    return {"job": live["id"], "track": _ANALYZE_TRACK.get(live["id"]),
            "progress": live.get("progress")}


async def h_library(request: web.Request) -> web.Response:
    folders = _music_folders()
    tracks = await asyncio.to_thread(library.scan_all, folders)
    played = await asyncio.to_thread(plays_store.load)
    for track in tracks:
        if isinstance(track.get("show"), dict) and track["hash"] in played:
            track["show"]["last_played"] = played[track["hash"]]
    return web.json_response({
        # `folder`/`exists` describe the main folder and stay for a panel
        # served before this update; `folders` is what the page renders.
        "folder": str(folders[0]),
        "exists": folders[0].is_dir(),
        "folders": [{"path": str(f), "exists": f.is_dir(),
                     "source": _folder_source(f, folders[0])}
                    for f in folders],
        "tracks": tracks,
        # An analysis already running, so the page waits for it instead of
        # offering buttons a second job would be refused on.
        "analyzing": _analyze_running(),
    })


def _rebuild_show(hash_hex: str) -> bool:
    """Hang a song's own show on the analysis it has now. True if it was.

    What the show does is its script, which somebody or a director decided:
    that is kept, and so is the version that was playing. A light the show
    uses that BRight cannot see today leaves the show alone, or it would
    come back without that light.
    """
    live = next((v for v in library.list_versions(hash_hex)["versions"]
                 if v["active"]), None)
    if live is None:
        return False
    show = library.load_show(hash_hex) or {}
    used = {cue.get("serial") for cue in show.get("cues") or []}
    away = [f for f in light_map.load()["fixtures"]
            if f.get("kind") == "lifx" and f.get("serial") in used
            and f.get("serial") not in ENGINE.devices]
    if away:
        log.warning("the show of %s was not built again: %s is not on the "
                    "network", hash_hex[:8], away[0].get("name"))
        return False
    try:
        script = json.loads(library.script_path(hash_hex).read_text())
        _compile_script(hash_hex, script, wrote=live.get("source") or "edit",
                        note="built again after the song was analyzed again")
    except Exception as exc:  # noqa: BLE001 — the show it has still plays
        log.warning("the show of %s was not built again: %s",
                    hash_hex[:8], exc)
        return False
    return True


async def h_library_analyze(request: web.Request) -> web.Response:
    body = await _json_body(request)
    force = bool(body.get("force"))
    # One track by its hash (a Library row's Analyze), or every track that
    # needs it.
    only = body.get("hash")
    if only is not None and not (isinstance(only, str)
                                 and re.fullmatch(r"[0-9a-f]{40}", only)):
        return web.json_response({"error": "not a track hash"}, status=400)
    folders = _music_folders()
    present = [f for f in folders if f.is_dir()]
    if not present:
        missing = ", ".join(str(f) for f in folders)
        return web.json_response(
            {"error": f"none of these folders exist: {missing} — put music in "
                      "one of them, or point the music_folder option (and "
                      "additional_music_folders) somewhere else"},
            status=404)
    job = jobs.start(
        "analyze-folder",
        lambda report: pipeline.analyze_folders(present, progress=report,
                                                force=force, only=only,
                                                rebuild=_rebuild_show))
    if job.get("already"):
        # Refused: one analysis at a time. The running job is named so the
        # page can wait for it, and never reported as this request's.
        return web.json_response(
            {"error": "Another analysis is already running; this one did "
                      "not start.",
             "already": True,
             **(_analyze_running() or {"job": job["id"]})}, status=409)
    _ANALYZE_TRACK[job["id"]] = only
    return web.json_response({"job": job["id"]}, status=202)


async def h_track_analysis(request: web.Request) -> web.Response:
    hash_hex = request.match_info["hash"]
    try:
        analysis = await asyncio.to_thread(library.load_analysis, hash_hex)
    except ValueError:
        return web.json_response({"error": "not a track hash"}, status=400)
    if analysis is None:
        return web.json_response({"error": "not analyzed yet"}, status=404)
    return web.json_response(analysis)


# ---------------------------------------------------------------------------
# The light map — the director's cast list
# ---------------------------------------------------------------------------
async def h_map(request: web.Request) -> web.Response:
    data = light_map.load()
    reachable = set(ENGINE.devices)
    for fixture in data["fixtures"]:
        if fixture.get("kind") == "lifx":
            fixture["reachable"] = fixture.get("serial") in reachable
    # The zones in use ride down with the map. They are not a stored list —
    # a zone exists exactly as long as a light is in it — so this is derived
    # on every read rather than kept, which is what stops a renamed-away zone
    # lingering in a picker forever.
    return web.json_response({**data, "roles": list(light_map.ROLES),
                              "switch_roles": list(light_map.SWITCH_ROLES),
                              "zones": room.zones(data["fixtures"])})


async def h_map_upsert(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        fixture = light_map.upsert(body)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"fixture": fixture})


async def h_map_areas(request: web.Request) -> web.Response:
    """The room Home Assistant already has for each light on the map.

    The zone suggestion reads names, and a house whose lights are all
    called "Light 7" has said nothing there. Home Assistant's own areas
    are where such a house put the answer (a bulb's device sits in an
    area; a switch light's entity or device does), so the panel asks for
    them over the connection it already uses for media. Best effort: with
    no answer (not under the Supervisor, or no admin rights) this is an
    empty map and the suggestion falls back to the names.

    Answers `{"areas": {fixture id: area name}}` for lights that have one.
    """
    registries = await _area_registries()
    if registries is None:
        return web.json_response({"areas": {}})
    return web.json_response({"areas": _fixture_areas(
        light_map.load()["fixtures"], *registries)})


async def _area_registries(timeout: float = ha_ws.TIMEOUT):
    """Home Assistant's area, device and entity registries, or None when it
    cannot be asked. Best effort: every caller has an answer without them."""
    areas, devices, entities = await asyncio.gather(
        ha_ws.command({"type": "config/area_registry/list"}, timeout=timeout),
        ha_ws.command({"type": "config/device_registry/list"}, timeout=timeout),
        ha_ws.command({"type": "config/entity_registry/list"}, timeout=timeout))
    if any("error" in r for r in (areas, devices, entities)):
        return None
    return (areas.get("result") or [], devices.get("result") or [],
            entities.get("result") or [])


def _fixture_areas(fixtures: list[dict], areas: list, devices: list,
                   entities: list) -> dict[str, str]:
    """Map each fixture id to its Home Assistant area name, where it has one."""
    by_serial, by_entity = _area_index(areas, devices, entities)
    out = {}
    for fixture in fixtures:
        area = (by_serial.get(str(fixture.get("serial") or "").lower())
                if fixture.get("kind") == "lifx"
                else by_entity.get(fixture.get("entity_id")))
        if area:
            out[fixture["id"]] = area
    return out


def _area_index(areas: list, devices: list,
                entities: list) -> tuple[dict[str, str], dict[str, str]]:
    """Area names by bulb serial (from a device's connections) and by entity."""
    names = {a.get("area_id"): str(a.get("name") or "").strip() for a in areas}
    by_serial: dict[str, str] = {}
    device_area: dict[str, str] = {}
    for device in devices:
        area = names.get(device.get("area_id")) or ""
        if not area:
            continue
        device_area[device.get("id")] = area
        # A connection is a pair, but an identifier is whatever its
        # integration registered: some still carry three parts, and
        # unpacking one into two raised and turned the whole bulb list
        # into a 500. The last part is the value either way.
        for entry in (list(device.get("connections") or [])
                      + list(device.get("identifiers") or [])):
            if not isinstance(entry, (list, tuple)) or not entry:
                continue
            serial = re.sub(r"[^0-9a-f]", "", str(entry[-1]).lower())
            if len(serial) == 12:
                by_serial[serial] = area
    by_entity = {}
    for entity in entities:
        area = (names.get(entity.get("area_id"))
                or device_area.get(entity.get("device_id")) or "")
        if area:
            by_entity[entity.get("entity_id")] = area
    return by_serial, by_entity


async def h_map_remove(request: web.Request) -> web.Response:
    if light_map.remove(request.match_info["fixture_id"]):
        return web.json_response({"ok": True})
    return web.json_response({"error": "no such fixture"}, status=404)


async def h_map_import_lifx(request: web.Request) -> web.Response:
    """Put found bulbs on the map: the ones named in `serials`, or every
    one when none is named. A light on the map plays in every show, so the
    panel names them first, grouped by room, and sends the ones ticked.
    `zones` (serial -> zone, the room the panel showed) and `role` ride
    along; a room name the map cannot hold as a zone is left off."""
    body = await _json_body(request)
    wanted = body.get("serials")
    devices = ENGINE.devices
    if isinstance(wanted, list):
        wanted = {str(s).lower() for s in wanted}
        devices = {k: v for k, v in devices.items() if k in wanted}
    zones = body.get("zones") if isinstance(body.get("zones"), dict) else {}
    role = body.get("role") if body.get("role") in light_map.ROLES else "lamp"
    added = light_map.merge_lifx(
        devices, zones={str(k).lower(): str(v) for k, v in zones.items()},
        role=role)
    return web.json_response({"added": added})


async def h_map_candidates(request: web.Request) -> web.Response:
    """Discovered bulbs that are not on the map yet, each with the room
    Home Assistant has it in (empty when it has none, or cannot be asked).

    The panel lists them by room so a person adds the rooms they mean: a
    bulb on the map plays in every show, and "add all 49" put the whole
    house in every show without saying where any of them were.
    """
    known = {f.get("serial") for f in light_map.load()["fixtures"]
             if f.get("kind") == "lifx"}
    # A copy: discovery may replace the registry while the area lookup
    # below is waiting on Home Assistant.
    devices = dict(ENGINE.devices)
    missing = sorted(s for s in devices if s not in known)
    by_serial: dict[str, str] = {}
    if missing:
        registries = await _area_registries(timeout=3.0)
        if registries is not None:
            # The room is best effort: a registry shape this cannot read
            # costs the rooms, never the list.
            try:
                by_serial, _ = _area_index(*registries)
            except (TypeError, ValueError, AttributeError):
                log.warning("could not read Home Assistant's rooms for the "
                            "found bulbs", exc_info=True)
    candidates = [
        {"serial": serial,
         "label": devices[serial].get("label") or serial,
         "ip": devices[serial].get("ip"),
         "rtt": devices[serial].get("rtt"),
         "area": by_serial.get(serial, "")}
        for serial in missing
    ]
    return web.json_response({"candidates": candidates,
                             "discovered": len(devices),
                             "roles": [r for r in light_map.ROLES
                                       if light_map.role_fits("lifx", r)]})


async def h_map_add_lifx(request: web.Request) -> web.Response:
    """Put one discovered bulb on the map, where the picker chose."""
    body = await _json_body(request)
    serial = str(body.get("serial", "")).lower()
    device = ENGINE.devices.get(serial)
    if device is None:
        return web.json_response(
            {"error": "that bulb has not been discovered — run Lab "
                      "discovery first"}, status=404)
    try:
        fixture = light_map.upsert({
            "kind": "lifx",
            "serial": serial,
            "label": str(body.get("label") or device.get("label") or serial),
            "role": body.get("role", "lamp"),
            "zone": body.get("zone", ""),
            "x": _number(body, "x", 0.5, 0.0, 1.0),
            "y": _number(body, "y", 0.5, 0.0, 1.0),
        })
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"fixture": fixture})


# ---------------------------------------------------------------------------
# Effects — the builder, its preview, and the presets it saves
# ---------------------------------------------------------------------------
def _map_fixtures() -> list[dict]:
    """Every fixture on the map, annotated with whether it can be reached.

    The builder works on the map, not on what answered a broadcast three
    minutes ago: an effect is designed for a room, and a bulb being off
    right now is not a reason to leave it out of the design. Reachability
    rides along so the preview can say which dots are hypothetical.
    """
    devices = ENGINE.devices
    out = []
    for fixture in light_map.load()["fixtures"]:
        if fixture.get("kind") == "lifx":
            device = devices.get(fixture.get("serial", ""))
            out.append({**fixture, "reachable": device is not None,
                        "rtt": (device or {}).get("rtt")})
        else:
            out.append({**fixture, "reachable": True})
    return out


# The bench's stand-in tune: a scale up and back down, an eighth-note
# apart, over a I-V-vi-IV turnaround. It exists because `melody` and
# `harmony` follow a song and the Effects tab has no song — and an effect
# that previews blank is indistinguishable from one that is broken. The
# bench was always a synthetic track (a BPM box and nothing else), so
# this is the same fiction extended to the two effects that need more
# than a beat: what you see is what the effect does with a simple tune,
# and what a real track does is the show editor's preview, which uses the
# real one.
_BENCH_SCALE = (0, 2, 4, 5, 7, 9, 11, 12, 11, 9, 7, 5, 4, 2)
_BENCH_CHORDS = (("C", 0, "maj"), ("G", 7, "maj"),
                 ("Am", 9, "min"), ("F", 5, "maj"))


def _preview_grid(body: dict) -> fx.Grid:
    """A beat grid from a BPM, because the bench has no track.

    Every effect that steps does so on beats, and a preview that ran on
    wall-clock seconds would be a preview of something the show never
    does. The BPM box in the builder is that grid.
    """
    bpm = _number(body, "bpm", 120, 30, 300)
    duration = _number(body, "duration_s", 12, 2, 60)
    beat_s = 60.0 / bpm
    beats = [round(i * beat_s, 4) for i in range(int(duration / beat_s) + 2)]
    step = beat_s / 2
    notes = []
    for index in range(int(duration / step) + 1):
        semitone = _BENCH_SCALE[index % len(_BENCH_SCALE)]
        notes.append({"t": round(index * step, 4), "d": round(step, 4),
                      "m": 60 + semitone, "pc": (60 + semitone) % 12,
                      "s": 0.9})
    chords = []
    for index in range(int(duration / (beat_s * 4)) + 1):
        name, root, quality = _BENCH_CHORDS[index % len(_BENCH_CHORDS)]
        chords.append({"t": round(index * beat_s * 4, 4), "name": name,
                       "root": root, "quality": quality, "confidence": 1.0})
    hop = 0.05
    swell = [round(0.25 + 0.7 * abs(((i * hop / (beat_s * 4)) % 1.0) - 0.5) * 2,
                   3)
             for i in range(int(duration / hop) + 1)]
    energy = {"hop_s": hop, "energy": swell, "low": swell, "mid": swell,
              "high": swell}
    # A stand-in backbeat, for the same reason as the stand-in tune: an
    # `accent` effect previewing blank on the bench is indistinguishable
    # from one that is broken. Kick on 1 and 3, snare on 2 and 4 — the
    # pattern the effect exists to answer, so its `band` control does
    # something visible on the bench rather than only on a real track.
    hits = []
    for index in range(len(beats)):
        low = index % 2 == 0
        hits.append({"t": beats[index], "strength": 0.95 if low else 0.7,
                     "band": "low" if low else "mid",
                     "tone": 0.8 if low else 0.3, "on_beat": True})
    return fx.Grid(beats, beats[::4], bpm, notes=notes, chords=chords,
                   energy=energy, hits=hits)


def _preview_palette(body: dict) -> list:
    palette = body.get("palette")
    cleaned = []
    if isinstance(palette, list):
        for pair in palette:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                try:
                    cleaned.append([float(pair[0]) % 360.0,
                                    min(1.0, max(0.0, float(pair[1])))])
                except (TypeError, ValueError):
                    continue
    if cleaned:
        return cleaned
    name = str(body.get("palette_name", "") or "")
    for entry_name, entry in director_palettes.PALETTES:
        if entry_name == name:
            return [list(pair) for pair in entry]
    return [list(pair) for pair in director_palettes.PALETTES[3][1]]


def _effects_from(body: dict) -> list[dict]:
    raw = body.get("effects")
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list) or not raw:
        raise ValueError("send an effect (or a list of them) to preview")
    return raw[:24]


async def h_director_check(request: web.Request) -> web.Response:
    """Walk the links between BRight and Claude and report each one.

    A job like every other Claude call, because the probe waits on the
    same listener a show does. `available()` answers one of six
    questions and the other five are why "it still fails" can survive
    several fixes.
    """
    return _claude_job("director-check",
                       lambda: asyncio.to_thread(director_check.check),
                       lambda result: result)


def _claude_job(name: str, run, shape) -> web.Response:
    """Start a Claude run as a job and hand back its id.

    Every route that asks Claude for something goes through here, because
    all four of them share one hard limit: **a Claude run is longer than
    the request that asked for it is allowed to live.** A show script is
    one long considered answer and can take minutes; ingress and Nabu
    Casa cut a request well before that, and what reaches the browser is
    not the panel's error message but the *absence* of a reply — Safari
    calls it `load failed`, Chrome `Failed to fetch`. So the compile
    button reported a network error about a director that was still
    working, and would go on to succeed and save the show nobody was
    told about.

    This is the same move `jobs.py` was written for and says so in its
    own docstring; the Library's analyze pass has always used it. The
    Claude routes awaited inline because when they were written the
    director was quicker — a smaller brief, a smaller model — which is
    exactly how a latent limit becomes a bug months later without a line
    of the code that breaks changing.

    `run` is called with no arguments and returns an awaitable; `shape`
    turns its result into the JSON body the panel expects, and runs
    inside the job so a slow render is not charged to the poller.
    """
    def _work():
        async def _go():
            return shape(await run())
        return _go()

    job = jobs.start(name, _work)
    # 409 for a second press while the first is still thinking: one
    # Claude run at a time per show, and the live job's id comes back so
    # the panel can follow the one that is already going rather than
    # reporting a collision at somebody who pressed twice.
    status = 409 if job.get("already") else 202
    return web.json_response({"job": job["id"], "running": True},
                             status=status)


async def h_effects_catalog(request: web.Request) -> web.Response:
    """Everything the builder needs to draw itself, in one read."""
    fixtures = _map_fixtures()
    zones = room.zones(fixtures)
    return web.json_response({
        "catalog": fx.catalog_payload(),
        "orders": list(fx.ORDERS),
        "default_order": fx.DEFAULT_ORDER,
        "default_align": fx.DEFAULT_ALIGN,
        "alignments": list(fx.ALIGNMENTS),
        "shapes": list(fx.SHAPES),
        "roles": list(light_map.ROLES),
        # What each role may do (`pulses`, `switch`): the panel counts the
        # lights an effect drives with the same rules `resolve_fixtures` uses.
        "role_rules": director_palettes.ROLE_RULES,
        "zones": zones,
        "fixtures": fixtures,
        "palettes": [{"name": name, "colours": [list(p) for p in colours]}
                     for name, colours in director_palettes.PALETTES],
        "presets": effect_presets.load(),
    })


async def h_effect_describe(request: web.Request) -> web.Response:
    """A sentence becomes one effect, in the builder, unsaved.

    It lands in the form rather than in a file on purpose: an effect you
    have not looked at is not an effect you want, and the preview is one
    press away. Nothing here writes.
    """
    body = await _json_body(request)
    description = str(body.get("description", "") or "")
    fixtures = _map_fixtures()
    if not fixtures:
        return web.json_response(
            {"error": "no lights on the map yet — the Light Map tab is where "
                      "an effect gets something to drive"}, status=409)
    if not claude_director.available():
        return web.json_response(
            {"error": "writing an effect from a description runs through "
                      "brAIn's task surface, and brAIn is not installed on "
                      "this Home Assistant. Everything else in this tab "
                      "works without it."}, status=409)
    # Started, not awaited — see `_claude_job`. A minute of Claude is
    # longer than the request that asked for it is allowed to live.
    return _claude_job("effect-describe",
                       lambda: asyncio.to_thread(
                           claude_director.write_effect, description,
                           fixtures),
                       lambda effect: {"effect": effect})


async def h_effect_invent(request: web.Request) -> web.Response:
    """Effects for this room, with nothing typed in.

    The other half of `describe`: knowing what to ask for assumes you
    already know what is possible in your own room, which is the thing
    somebody with a new light map most reliably does not. Same room
    description, same catalog, same validator — these are ordinary effects
    that arrive unsaved, and each carries one sentence about why it suits
    the room, which is the part that makes the list worth reading rather
    than six names to click through.
    """
    body = await _json_body(request)
    try:
        count = int(body.get("count", 4))
    except (TypeError, ValueError):
        count = 4
    fixtures = _map_fixtures()
    if not fixtures:
        return web.json_response(
            {"error": "no lights on the map yet — the Light Map tab is where "
                      "an effect gets something to drive"}, status=409)
    if not claude_director.available():
        return web.json_response(
            {"error": "inventing effects runs through brAIn's task surface, "
                      "and brAIn is not installed on this Home Assistant. "
                      "Everything else in this tab works without it."},
            status=409)
    return _claude_job("effect-invent",
                       lambda: asyncio.to_thread(
                           claude_director.invent_effects, fixtures, count),
                       lambda effects: {"effects": effects})


async def h_effects_preview(request: web.Request) -> web.Response:
    """One or more effects, rendered on the bench.

    Answers with frames (what the panel animates), the cue figures (what
    it would cost on the wire) and the rate verdict — all from the same
    render, so the picture and the packets cannot disagree.
    """
    body = await _json_body(request)
    try:
        effects = _effects_from(body)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    fixtures = _map_fixtures()
    if not fixtures:
        return web.json_response(
            {"error": "the light map is empty — add some lights first, "
                      "because an effect is a thing lights do"}, status=409)
    duration = _number(body, "duration_s", 12, 2, 60)
    grid = _preview_grid(body)
    palette = _preview_palette(body)
    try:
        rendered = await asyncio.to_thread(
            compiler.compile_preview, effects, fixtures, grid=grid,
            duration_s=duration, palette=palette,
            base_brightness=_number(body, "base_brightness", 0.35, 0, 1),
            source=ENGINE.source)
    except fx.EffectError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    frames = await asyncio.to_thread(
        fx.simulate, rendered["actions"], fixtures, duration_s=duration,
        fps=int(_number(body, "fps", 15, 4, 30)))
    return web.json_response({
        "preview": frames,
        "effects": rendered["effects"],
        "cues": len(rendered["cues"]),
        "peak_per_device_hz": rendered["peak_per_device_hz"],
        "over_budget": rendered["over_budget"],
        "budget_hz": compiler.MAX_RATE_HZ,
        "busiest_device": rendered["busiest_device"],
    })


async def h_effects_live(request: web.Request) -> web.Response:
    """Run the effect on the actual bulbs, with no music behind it."""
    body = await _json_body(request)
    try:
        effects = _effects_from(body)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    fixtures = [f for f in _map_fixtures() if f.get("reachable")]
    if not fixtures:
        return web.json_response(
            {"error": "none of the mapped lights are reachable — run Lab "
                      "discovery, or preview it on screen instead"},
            status=409)
    duration = _number(body, "duration_s", 12, 2, 60)
    try:
        rendered = await asyncio.to_thread(
            compiler.compile_preview, effects, fixtures,
            grid=_preview_grid(body), duration_s=duration,
            palette=_preview_palette(body),
            base_brightness=_number(body, "base_brightness", 0.35, 0, 1),
            source=ENGINE.source)
    except fx.EffectError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    if rendered["over_budget"]:
        return web.json_response(
            {"error": f"that would send {rendered['peak_per_device_hz']:.0f} "
                      f"messages a second to one bulb — the ceiling is "
                      f"{compiler.MAX_RATE_HZ:.0f}. Slow it down or narrow "
                      f"what it runs on."}, status=422)
    label = str(body.get("label") or "effect preview")[:60]
    result = await _conductor().run_cues(
        rendered["cues"], duration_s=duration + 1.0, label=label)
    return web.json_response(result, status=200 if result.get("ok") else 409)


async def h_effect_presets(request: web.Request) -> web.Response:
    return web.json_response({"presets": effect_presets.load()})


async def h_effect_preset_save(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        effect = fx.clean_effect(body.get("effect"))
        preset = effect_presets.save(body.get("name", ""), effect,
                                     body.get("note", ""))
    except (ValueError, fx.EffectError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response({"preset": preset,
                              "presets": effect_presets.load()})


async def h_effect_preset_remove(request: web.Request) -> web.Response:
    if effect_presets.remove(request.match_info["name"]):
        return web.json_response({"ok": True, "presets": effect_presets.load()})
    return web.json_response({"error": "no preset by that name"}, status=404)


# ---------------------------------------------------------------------------
# Parties — a saved evening, startable by name
# ---------------------------------------------------------------------------
async def h_parties(request: web.Request) -> web.Response:
    return web.json_response({"parties": parties_store.load()})


async def h_party_save(request: web.Request) -> web.Response:
    body = await _json_body(request)
    try:
        party = parties_store.save(body)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    _publish_parties()
    return web.json_response({"party": party,
                              "parties": parties_store.load()})


async def h_party_remove(request: web.Request) -> web.Response:
    if parties_store.remove(request.match_info["name"]):
        _publish_parties()
        return web.json_response({"ok": True,
                                  "parties": parties_store.load()})
    return web.json_response({"error": "no party by that name"}, status=404)


async def h_party_list_for_bridge(request: web.Request) -> web.Response:
    """The same list, over POST, because the bridge only speaks POST."""
    return web.json_response({"ok": True,
                              "parties": [p["name"] for p in parties_store.load()]})


async def h_status_for_bridge(request: web.Request) -> web.Response:
    """What BRight is doing and what it could do — for Home Assistant and brAIn.

    The show state, the saved sets by name, and the tracks with a show
    ready to run. Trimmed to what a caller choosing a party or a track
    needs: a track's path is what `start_show` takes, its name is what a
    person says, and whether a show exists is the difference between it
    starting now and it being compiled first.

    `parties_only` skips the library: a scan hashes every new file under
    every music folder, which is the expensive half of this answer and
    none of what "start the Friday party" needs. It answers with what is
    playing and the saved sets, each with its speaker and how many songs
    it names (0 for a set that plays a folder).

    Both say whether there is a speaker to play on (`_can_play`), in the
    page's own words: a caller that finds Play off can say why.
    """
    body = await _json_body(request)
    state = dict(_conductor().state or {})
    # The last answer while a show runs, as in `_watch_speakers`.
    speaker = _SPEAKER_SAID.get("answer") if state.get("active") else None
    if speaker is None:
        speaker = await _speakers()
        speaker.pop("profiles")
    playing = {k: state.get(k) for k in
               ("status", "active", "lights_busy", "party",
                "media_player") if k in state}
    if state.get("track"):
        playing["title"] = state["track"]
    if body.get("parties_only") is True:
        return web.json_response({
            "ok": True, "state": playing, **speaker,
            "parties": [{"name": p.get("name"),
                         "media_player": p.get("media_player"),
                         "songs": len(p.get("tracks") or []),
                         "folder": p.get("folder")}
                        for p in parties_store.load()],
        })
    folders = _music_folders()
    tracks = await asyncio.to_thread(library.scan_all, folders)
    return web.json_response({
        "ok": True,
        "state": playing,
        **speaker,
        "parties": [p["name"] for p in parties_store.load()],
        "tracks": [{"name": t.get("name"), "file": t.get("file"),
                    "analyzed": bool(t.get("analyzed")), "has_show": bool(t.get("show"))}
                   for t in tracks][:200],
        "track_count": len(tracks),
    })


def _publish_parties() -> None:
    """Mirror the party names where Home Assistant can see them.

    /data is invisible to Core, and "which parties exist" is a question a
    dashboard asks. The mirror is derived and never read back — the store
    under /data is the record.
    """
    target = SHARED_DIR / "parties.json"
    if not SHARED_DIR.parent.is_dir():
        return
    try:
        SHARED_DIR.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(
            target, {"parties": [p["name"] for p in parties_store.load()],
                     "updated_at": time.time()}, indent=2)
    except OSError as exc:
        log.warning("could not mirror the party list: %s", exc)


# ---------------------------------------------------------------------------
# Compile — script tier + THE compiler, per track
# ---------------------------------------------------------------------------
async def h_show_compile(request: web.Request) -> web.Response:
    body = await _json_body(request)
    hash_hex = str(body.get("track_hash", ""))
    # `director` overrides the option for THIS compile, which is what makes
    # "rewrite this one with Claude" a button rather than a settings trip.
    # The option stays the default, because it is the answer for every show
    # nobody has an opinion about.
    asked = str(body.get("director", "") or "").strip().lower()
    if asked and asked not in ("auto", "claude", "algorithmic"):
        return web.json_response(
            {"error": f"director must be auto, claude or algorithmic "
                      f"(not {asked!r})"}, status=400)
    mode = asked or _options_from_env()["director_mode"]
    vibe = str(body.get("vibe", "") or "").strip()[:200] or None
    writer = None
    if mode in ("auto", "claude") and claude_director.available():
        writer = claude_director.write_script
    elif mode == "claude":
        return web.json_response(
            {"error": "director_mode is 'claude' but brAIn is not installed "
                      "— the Claude director runs through brAIn's task "
                      "surface. Install brAIn or switch to 'auto'."},
            status=409)
    def _payload(show: dict) -> dict:
        return {
            "tier": show["tier"],
            "palette": show.get("palette_name"),
            "stats": show["stats"],
            # The whole point of the override: a caller that asked for
            # Claude has to be told whether it got Claude, in the same
            # answer. A show tagged `algorithmic` with no reason beside it
            # is how a week of silent fallbacks went unnoticed.
            "director": show.get("director"),
        }

    return _claude_job(f"compile:{hash_hex[:12]}",
                       lambda: asyncio.to_thread(
                           director_build.build_show, hash_hex,
                           ENGINE.devices, ENGINE.source, mode, writer, vibe),
                       _payload)


def _waveform_payload(hash_hex: str) -> tuple[int, dict]:
    """The song as something to look at, with its landmarks.

    Everything a person needs to see WHEN things happen: the shape of the
    audio, and the beats, sections and drops the show is hung off. They
    travel together because they are drawn together — two requests would
    let the picture and the marks disagree about which track they are of.

    An analysis made before envelopes existed has none, so one is computed
    from the file and folded back in rather than making somebody re-analyse
    a library to get a picture. That costs an ffmpeg pass, once, and only
    for old analyses.
    """
    if not library.is_track_hash(hash_hex):
        return 400, {"error": "not a track hash"}
    analysis = library.load_analysis(hash_hex)
    if analysis is None:
        return 404, {"error": "not analyzed yet — the Library tab analyses a "
                              "track before there is anything to show"}
    envelope = analysis.get("envelope")
    if not envelope:
        path = Path(analysis.get("file") or "")
        if not path.is_file():
            return 409, {"error": f"this track was analysed before BRight drew "
                                  f"waveforms, and the file it was analysed "
                                  f"from ({path or 'unknown'}) is not there "
                                  f"any more — re-analyse it from the Library "
                                  f"tab"}
        try:
            envelope = features.envelope(decode.pcm(path))
        except (OSError, ValueError) as exc:
            return 422, {"error": f"could not read the audio: "
                                  f"{playback_check.flat(exc)}"}
        analysis["envelope"] = envelope
        library.save_analysis(hash_hex, analysis)
    tags = analysis.get("tags") or {}
    return 200, {
        "envelope": envelope,
        "duration_s": library.duration_of(analysis),
        "bpm": analysis.get("bpm"),
        "title": tags.get("title") or "",
        "artist": tags.get("artist") or "",
        # Downbeats rather than every beat: at four minutes a beat every
        # half second is 480 lines on a 900px canvas, which is a grey wash
        # and not a grid. The bar lines are what a person can actually
        # count against.
        "downbeats": analysis.get("downbeats") or [],
        "sections": analysis.get("sections") or [],
        "drops": analysis.get("drops") or [],
        # The same lanes the editor's outline carries, from the same
        # function — the party view draws the song too, and two encodings
        # of "what is this track playing" would drift the first time one
        # of them gained a field.
        **director_preview.music_lanes(analysis),
    }


async def h_track_waveform(request: web.Request) -> web.Response:
    hash_hex = request.match_info["hash"]
    status, payload = await asyncio.to_thread(_waveform_payload, hash_hex)
    return web.json_response(payload, status=status)


async def h_show_prompt(request: web.Request) -> web.Response:
    """Exactly what Claude is handed for this track.

    Built by the same function that builds it for a real run rather than
    described, because a page describing the prompt is a second copy of it
    and would start lying the first time the real one changed. Nothing here
    runs Claude or costs anything — it is the brief, readable before you
    decide to spend a couple of minutes on the answer, and it is the
    fastest way to see whether the director actually knows about the room
    you drew.
    """
    hash_hex = request.match_info["hash"]
    try:
        analysis = await asyncio.to_thread(library.load_analysis, hash_hex)
    except ValueError:
        return web.json_response({"error": "not a track hash"}, status=400)
    if analysis is None:
        return web.json_response(
            {"error": "not analyzed yet — the Library tab analyses a track "
                      "before there is anything to brief Claude about"},
            status=404)
    fixtures = director_build.fixtures_for_show(ENGINE.devices)
    if not fixtures:
        return web.json_response(
            {"error": "no reachable fixtures — run Lab discovery, then place "
                      "your lights on the Light Map"}, status=409)
    vibe = str(request.query.get("vibe", "") or "").strip()[:200] or None
    prompt = await asyncio.to_thread(
        claude_director.digest, analysis, fixtures, vibe)
    return web.json_response({
        "prompt": prompt,
        "chars": len(prompt),
        "fixtures": len(fixtures),
        "available": claude_director.available(),
    })


async def h_show_director(request: web.Request) -> web.Response:
    """How the show on disk came to be written — read back later.

    The compile response carries this too, but a panel showing a show it
    did not just compile has no other way to ask, and "was this one
    actually Claude's?" is the question the Shows list is most often
    being scanned for.
    """
    hash_hex = request.match_info["hash"]
    try:
        report = await asyncio.to_thread(director_build.load_report, hash_hex)
    except ValueError:
        return web.json_response({"error": "not a track hash"}, status=400)
    if report is None:
        return web.json_response(
            {"error": "no record of how this show was written — it predates "
                      "the record, or it has not been compiled yet"},
            status=404)
    return web.json_response(report)


# ---------------------------------------------------------------------------
# The show script — the file the whole show is, opened for editing
# ---------------------------------------------------------------------------
def _script_payload(hash_hex: str) -> tuple[int, dict]:
    analysis = library.load_analysis(hash_hex)
    if analysis is None:
        return 404, {"error": "track not analyzed — run the Library tab first"}
    script = None
    try:
        script = json.loads(library.script_path(hash_hex).read_text())
    except (OSError, ValueError):
        # No script yet (never compiled) or an unreadable one. Either way
        # the honest answer is "nothing to edit yet", not an error about
        # a file the person has never heard of.
        pass
    show = library.load_show(hash_hex)
    mirror = library.find_mirror(hash_hex)
    return 200, {
        "track_hash": hash_hex,
        "title": (analysis.get("tags") or {}).get("title") or hash_hex[:8],
        "bpm": analysis.get("bpm"),
        "duration_s": library.duration_of(analysis),
        "script": script,
        "compiled": bool(show and show.get("cues")),
        "stats": (show or {}).get("stats"),
        "effects": (show or {}).get("effects"),
        "file": str(mirror) if mirror else None,
        **library.list_versions(hash_hex),
    }


# ---------------------------------------------------------------------------
# Show versions — every show this track has had, and which one plays
# ---------------------------------------------------------------------------
def _version_title(hash_hex: str) -> str:
    analysis = library.load_analysis(hash_hex) or {}
    return (analysis.get("tags") or {}).get("title") or ""


async def h_show_versions(request: web.Request) -> web.Response:
    hash_hex = request.match_info["hash"]
    try:
        return web.json_response(
            await asyncio.to_thread(library.list_versions, hash_hex))
    except ValueError:
        return web.json_response({"error": "not a track hash"}, status=400)


async def _version_action(request: web.Request, run) -> web.Response:
    """The three version verbs share their whole error surface.

    A bad hash, a version id that is not one, and a version that has gone
    are all ValueError from the store with a sentence already in them —
    which is the point of raising them there rather than checking here in
    three places that would each phrase it differently.
    """
    hash_hex = request.match_info["hash"]
    version_id = request.match_info["id"]
    try:
        result = await asyncio.to_thread(run, hash_hex, version_id)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except OSError as exc:
        return web.json_response({"error": str(exc)}, status=500)
    payload = await asyncio.to_thread(library.list_versions, hash_hex)
    return web.json_response({**payload,
                              "changed": result if isinstance(result, dict)
                              else None})


async def h_show_version_activate(request: web.Request) -> web.Response:
    """Make an older show this track's live one.

    A show that is playing right now is deliberately not stopped: the
    conductor is running off a cue list it already loaded, and yanking
    the room mid-song to apply a version change nobody asked to hear
    immediately would be the surprising answer. It plays next time.
    """
    return await _version_action(
        request,
        lambda h, v: library.activate_version(h, v, _version_title(h)))


async def h_show_version_rename(request: web.Request) -> web.Response:
    body = await _json_body(request)
    name = str(body.get("name", "") or "")
    return await _version_action(
        request, lambda h, v: library.rename_version(h, v, name))


async def h_show_version_delete(request: web.Request) -> web.Response:
    return await _version_action(request, library.delete_version)


async def h_show_script(request: web.Request) -> web.Response:
    try:
        library.analysis_path(request.match_info["hash"])
    except ValueError:
        return web.json_response({"error": "not a track hash"}, status=400)
    status, payload = await asyncio.to_thread(
        _script_payload, request.match_info["hash"])
    return web.json_response(payload, status=status)


def _compile_script(hash_hex: str, script: dict, *, wrote: str = "edit",
                    note: str = "") -> dict:
    analysis = library.load_analysis(hash_hex)
    if analysis is None:
        raise ValueError("track not analyzed — run the Library tab first")
    # Saved effects are resolved before validating, because the validator
    # reads an effect by its type and a `use` has none until it is
    # expanded; compile_and_save expanding again finds nothing left to do.
    script = effect_presets.expand_script(script)
    problems = choreographer.validate_script(script)
    if problems:
        raise ValueError("this script will not run: " + "; ".join(problems[:6]))
    fixtures = director_build.fixtures_for_show(ENGINE.devices)
    if not fixtures:
        raise ValueError("no reachable fixtures — run Lab discovery, then "
                         "place your lights on the Light Map")
    script = {**script, "track_hash": hash_hex,
              "tier": script.get("tier") or "edited"}
    return director_build.compile_and_save(hash_hex, script, analysis,
                                           fixtures, ENGINE.source,
                                           wrote=wrote, note=note)


async def h_show_script_save(request: web.Request) -> web.Response:
    """Take an edited script, compile it, keep it.

    The same door the director's own output goes through — validator,
    compiler, rate budget, mirror — because "automatic but editable" is
    only true if the edited version is not a second-class show.
    """
    hash_hex = request.match_info["hash"]
    body = await _json_body(request)
    script = body.get("script")
    if isinstance(script, str):
        try:
            script = json.loads(script)
        except ValueError as exc:
            return web.json_response(
                {"error": f"that is not valid JSON — {exc}"}, status=400)
    if not isinstance(script, dict):
        return web.json_response({"error": "send the script as an object"},
                                 status=400)
    try:
        show = await asyncio.to_thread(_compile_script, hash_hex, script)
    except CompileError as exc:
        return web.json_response({"error": str(exc)}, status=422)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    status, payload = await asyncio.to_thread(_script_payload, hash_hex)
    return web.json_response({**payload, "stats": show["stats"]})


async def _import_mirror(hash_hex: str) -> tuple[int, dict]:
    """Read the hand-edited file for a track back and compile it.

    (status, body): the compiled show, or the refusal in the panel's own
    words — the JSON parser's line for a broken file, the validator's or
    the compiler's reason for a script that will not run."""
    try:
        script = await asyncio.to_thread(library.read_mirrored_script, hash_hex)
    except ValueError as exc:
        return 400, {"error": str(exc)}
    if script is None:
        return 404, {"error": "there is no file to read yet — compile the "
                              "show once and it appears in "
                              "/config/.bright/shows/"}
    try:
        show = await asyncio.to_thread(
            _compile_script, hash_hex, script, wrote="import",
            note="read back from the file on the shared volume")
    except CompileError as exc:
        return 422, {"error": str(exc)}
    except ValueError as exc:
        return 400, {"error": str(exc)}
    return 200, {"show": show}


async def h_show_script_import(request: web.Request) -> web.Response:
    """Read the hand-edited file back off the shared volume and compile it."""
    hash_hex = request.match_info["hash"]
    status, body = await _import_mirror(hash_hex)
    if status != 200:
        return web.json_response(body, status=status)
    _, payload = await asyncio.to_thread(_script_payload, hash_hex)
    return web.json_response({**payload, "stats": body["show"]["stats"],
                              "imported": True})


async def h_import_show_for_bridge(request: web.Request) -> web.Response:
    """`bright.import_show`: the edited mirror file becomes the live show.

    `track` is the file name in /config/.bright/shows or the track's hash,
    because the file name is what brAIn has in front of it after editing
    one. The answer is the show's size and where it came from rather than
    the script itself, which is the file the caller already has."""
    body = await _json_body(request)
    try:
        hash_hex = await asyncio.to_thread(
            library.resolve_track, str(body.get("track", "") or ""))
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    status, result = await _import_mirror(hash_hex)
    if status != 200:
        return web.json_response(result, status=status)
    show = result["show"]
    mirror = library.find_mirror(hash_hex)
    return web.json_response({
        "ok": True, "imported": True, "track_hash": hash_hex,
        "title": _version_title(hash_hex) or hash_hex[:8],
        "file": mirror.name if mirror else None,
        "version_id": show.get("version_id"),
        "cues": (show.get("stats") or {}).get("cues"),
        "peak_per_device_hz": (show.get("stats") or {}).get(
            "peak_per_device_hz"),
    })


async def h_show_revise(request: web.Request) -> web.Response:
    """Notes on a show somebody watched, applied by the Claude director.

    The request waits for the whole revision — same posture as compile,
    which already lives with a minutes-long director run — and nothing is
    written unless the revised script validates and compiles, so a failed
    revision costs an error message and never the show.
    """
    hash_hex = request.match_info["hash"]
    body = await _json_body(request)
    feedback = str(body.get("feedback", "") or "").strip()
    if not feedback:
        return web.json_response({"error": "say what you want changed first"},
                                 status=400)
    if not claude_director.available():
        return web.json_response(
            {"error": "brAIn is not installed — revising a show with Claude "
                      "runs through brAIn's task surface"}, status=409)
    def _payload(show: dict) -> dict:
        _, script = _script_payload(hash_hex)
        return {**script, "stats": show["stats"],
                "director": show.get("director"), "revised": True}

    return _claude_job(f"revise:{hash_hex[:12]}",
                       lambda: asyncio.to_thread(
                           director_build.revise_show, hash_hex,
                           ENGINE.devices, ENGINE.source, feedback,
                           claude_director.revise_script),
                       _payload)


def _preview_inputs(hash_hex: str, body: dict) -> tuple[dict, list[dict], dict]:
    """The script, the cast and the song a preview is about.

    The script comes from the REQUEST when the editor sent one and from
    disk otherwise, and that is the whole reason the editor can be live:
    what you are looking at is the show as currently edited, not the show
    as last saved. Nothing here writes anything.

    Raises ValueError with a person-readable message.
    """
    analysis = library.load_analysis(hash_hex)
    if analysis is None:
        raise ValueError("track not analyzed — run the Library tab first")
    script = body.get("script")
    if isinstance(script, str):
        try:
            script = json.loads(script)
        except ValueError as exc:
            raise ValueError(f"that script is not valid JSON: {exc}") from None
    if not isinstance(script, dict):
        try:
            script = json.loads(library.script_path(hash_hex).read_text())
        except (OSError, ValueError):
            raise ValueError("no show for this track yet — compile one "
                             "first, then it can be edited") from None
    fixtures = director_build.fixtures_for_show(ENGINE.devices)
    if not fixtures:
        raise ValueError("no reachable fixtures — run Lab discovery, then "
                         "place your lights on the Light Map")
    return script, fixtures, analysis


async def h_show_preview(request: web.Request) -> web.Response:
    """The room at an instant, and for a few seconds either side of it.

    This is the scrub path, so it is the one that has to stay cheap: a
    window of frames, not the whole show, and no writes of any kind. An
    unfinished edit is previewed rather than refused — the compiler's own
    refusals (a flooded bulb, an impossible selection) still come back
    here, which is how you find out you have asked for too much while you
    are still typing rather than at save.
    """
    hash_hex = request.match_info["hash"]
    body = await _json_body(request)
    start_s = _number(body, "start_s", 0.0, 0.0, 100000.0)
    span_s = _number(body, "span_s", director_preview.WINDOW_S, 0.5, 60.0)

    def _run() -> dict:
        script, fixtures, analysis = _preview_inputs(hash_hex, body)
        return director_preview.window(script, fixtures, analysis,
                                       start_s=start_s, span_s=span_s)

    try:
        return web.json_response(await asyncio.to_thread(_run))
    except (ValueError, compiler.CompileError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def h_show_outline(request: web.Request) -> web.Response:
    """The whole show at a glance: the strip, and the furniture behind it.

    Asked for once per edit rather than once per scrub, which is why it
    can afford to simulate the entire song.
    """
    hash_hex = request.match_info["hash"]
    body = await _json_body(request)
    columns = int(_number(body, "columns", director_preview.OVERVIEW_COLUMNS,
                          24, 1200))

    def _run() -> dict:
        script, fixtures, analysis = _preview_inputs(hash_hex, body)
        return {
            **director_preview.overview(script, fixtures, analysis,
                                        columns=columns),
            "timeline": director_preview.timeline(script, analysis),
        }

    try:
        return web.json_response(await asyncio.to_thread(_run))
    except (ValueError, compiler.CompileError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def h_show_cues(request: web.Request) -> web.Response:
    """The compiled timeline, readable — what actually goes on the wire.

    Without the packets: a base64 datagram per row is most of the file
    and none of the meaning. What a person needs from a cue list is when,
    which light, and which effect asked for it.
    """
    hash_hex = request.match_info["hash"]
    try:
        show = await asyncio.to_thread(library.load_show, hash_hex)
    except ValueError:
        return web.json_response({"error": "not a track hash"}, status=400)
    if not show:
        return web.json_response({"error": "not compiled yet"}, status=404)
    limit = int(_number(dict(request.query), "limit", 500, 1, 5000))
    offset = int(_number(dict(request.query), "offset", 0, 0, 100000))
    cues = show.get("cues") or []
    rows = [{"t": c["t"], "ch": c["ch"], "lead_ms": c.get("lead_ms"),
             "target": c.get("serial") or (c.get("data") or {}).get("entity_id"),
             "desc": c.get("desc")}
            for c in cues[offset:offset + limit]]
    return web.json_response({"total": len(cues), "offset": offset,
                              "cues": rows, "stats": show.get("stats"),
                              "effects": show.get("effects")})


# ---------------------------------------------------------------------------
# Shows — compiled choreography when it exists, the metronome otherwise
# ---------------------------------------------------------------------------
CONDUCTOR: conductor_mod.Conductor | None = None
# The manual session's clips and transport. `_live()` is in the Manual
# section below, beside the ops it serves.
LIVE: live_mod.LiveClips | None = None


def _conductor() -> conductor_mod.Conductor:
    global CONDUCTOR
    if CONDUCTOR is None:
        CONDUCTOR = conductor_mod.Conductor(ENGINE)
        # Every stop — Stop pressed anywhere, or a show/party starting,
        # which stops first — takes the Manual tab's clips with it.
        CONDUCTOR.before_stop = _live().stop_all
    return CONDUCTOR


def _claude_writes(mode: str) -> bool:
    return mode in ("auto", "claude") and claude_director.available()


def _show_to_play(hash_hex: str, version: str | None = None) -> dict | None:
    """What a song plays: its own show, or one from the built-in director.

    Blocking; call it in a thread. Where Claude writes no shows, the built-in
    director's is the show and is saved as one. Where Claude does, it is only
    what plays now: saved, the song would count as choreographed and Claude
    would never get to it. The beat pulses are what is left for a song the
    director cannot score, and they stay on the Light Map like any show: a
    bulb that was only discovered belongs to a room nobody offered.
    """
    mapped = {f["serial"]: ENGINE.devices[f["serial"]]
              for f in light_map.lifx_fixtures(ENGINE.devices)}
    show = conductor_mod.load_show_for_track(
        hash_hex, mapped, ENGINE.source, version=version)
    if show is None or show["tier"] != "metronome":
        return show
    mode = _options_from_env()["director_mode"]
    try:
        if mode == "claude" or _claude_writes(mode):
            built = director_build.floor_show(
                hash_hex, ENGINE.devices, ENGINE.source)
        else:
            built = director_build.build_show(
                hash_hex, ENGINE.devices, ENGINE.source, mode)
    except Exception as exc:  # noqa: BLE001 — it still has its beats
        log.warning("no show for %s, playing its beats: %s", hash_hex[:8], exc)
        return show
    return {**show, "cues": built["cues"], "tier": built["tier"]}


async def _find_media_source() -> None:
    """Learn what Home Assistant calls /media, before a media id is built.

    It is only in memory, so after a restart a home whose source is not
    called `local` could play nothing until somebody opened Calibrate.
    Bounded: an unanswered question must not hold up the music, and the
    default is right in most homes.
    """
    if media_source.state()["discovered"] \
            or await asyncio.to_thread(_ensure_reference):
        return
    try:
        await asyncio.wait_for(media_source.ensure(), 4.0)
    except asyncio.TimeoutError:
        log.warning("could not ask Home Assistant what it calls /media")


async def _start_show_for(hash_hex: str, media_player: str,
                          *, metronome: bool = False,
                          serials: list[str] | None = None
                          ) -> tuple[int, dict]:
    # A bulb selection reaches the METRONOME only: its cues are built from
    # the device list, so filtering the list is filtering the show. A
    # compiled show's cues are already built; parties filter those at
    # dispatch (filter_cues), which is a different door for a different
    # caller.
    # With no selection the metronome keeps to the Light Map too.
    if metronome and serials:
        wanted = set(serials)
        if not wanted & set(ENGINE.devices):
            return 409, {"error": "none of the selected bulbs are known — "
                                  "run Lab discovery first"}
    else:
        wanted = {f["serial"] for f in light_map.lifx_fixtures(ENGINE.devices)}
    await _find_media_source()
    try:
        if metronome:
            show = await asyncio.to_thread(
                lambda: conductor_mod.load_show_for_track(
                    hash_hex, {s: d for s, d in ENGINE.devices.items()
                               if s in wanted},
                    ENGINE.source, metronome=True))
        else:
            show = await asyncio.to_thread(_show_to_play, hash_hex)
    except ValueError:
        return 400, {"error": "not a track hash"}
    if show is None:
        return 404, {"error": "track not analyzed — run the Library tab first"}
    if not show["cues"]:
        return 409, {"error": "no reachable fixtures — run Lab discovery, "
                              "then place your lights on the Light Map"}
    if show["media_content_id"] is None:
        return 409, {"error": "track is outside /media, so the player "
                              "cannot be handed it"}
    result = await _conductor().start(
        show["cues"], media_player=media_player,
        media_content_id=show["media_content_id"], title=show["title"],
        duration_s=show["duration_s"],
        track_hash=show.get("track_hash", ""),
        counts_as_played=not metronome)
    return (200 if result.get("ok") else 409), result


NOT_A_SPEAKER = ("media_player must be a media player entity id, like "
                 "media_player.living_room")


async def h_show_start(request: web.Request) -> web.Response:
    body = await _json_body(request)
    media_player = _entity(body)
    if media_player is None and body.get("media_player"):
        return web.json_response({"error": NOT_A_SPEAKER}, status=400)
    if media_player is None:
        media_player = calibration_store.best_entity()
    if media_player is None:
        return web.json_response(
            {"error": "no media_player given and none calibrated yet"},
            status=400)
    track = str(body.get("track", ""))
    hash_hex = str(body.get("track_hash", ""))
    if track and not hash_hex:
        # The wire names a file we will open (to hash it) and hand to the
        # media player — it may only ever be a file under /media, and that
        # is one rule with one implementation (`_under_media`), not a second
        # copy of the string arithmetic to keep in step with the first.
        path = _under_media(track)
        if path is None or path == MEDIA_DIR:
            return web.json_response({"error": "track must live under /media"},
                                     status=400)
        if not path.is_file():
            return web.json_response({"error": f"no such track: {path}"},
                                     status=404)
        hash_hex = await asyncio.to_thread(library.track_hash, path)
    if not hash_hex:
        return web.json_response({"error": "track or track_hash required"},
                                 status=400)
    # One handler serves /start_show and /metronome — everything about
    # them is identical except which cues play, so the path is the flag.
    # The sync proof MUST get the metronome even when a compiled show
    # exists: it is a demo of the clock, not a way to start the evening.
    metronome = request.path.endswith("/metronome")
    serials = [str(x) for x in (body.get("serials") or [])
               if isinstance(x, str)]
    status, payload = await _start_show_for(hash_hex, media_player,
                                            metronome=metronome,
                                            serials=serials or None)
    return web.json_response(payload, status=status)


async def h_show_nudge(request: web.Request) -> web.Response:
    """Trim the running show's sync by ear, a few ms per press."""
    body = await _json_body(request)
    try:
        ms = float(body.get("ms", 0))
    except (TypeError, ValueError):
        return web.json_response({"error": "ms must be a number"}, status=400)
    if not ms:
        return web.json_response({"error": "ms must be non-zero"}, status=400)
    result = _conductor().nudge(ms)
    return web.json_response(result, status=200 if result.get("ok") else 409)


async def h_show_nudge_keep(request: web.Request) -> web.Response:
    result = await asyncio.to_thread(_conductor().keep_nudge)
    return web.json_response(result, status=200 if result.get("ok") else 409)


async def h_show_autosync(request: web.Request) -> web.Response:
    """The phone listened to the room; line the lights up with what it
    heard. The page has already mapped its record-start moment onto OUR
    clock (via /api/calibrate/ping), same contract as the calibration
    wizard — the arithmetic here never compares two different clocks."""
    body = await _json_body(request)
    try:
        record_start_ms = float(body["record_start_epoch_ms"])
        wav = base64.b64decode(str(body["wav_b64"]))
    except (KeyError, ValueError, TypeError):
        return web.json_response({"error": "missing recording fields"},
                                 status=400)
    conductor = _conductor()
    state = conductor.state
    if not state.get("active") or not conductor.clock.anchored:
        return web.json_response(
            {"error": "nothing is playing to sync against"}, status=409)
    track_hash = str(state.get("track_hash") or "")
    analysis = await asyncio.to_thread(library.load_analysis, track_hash) \
        if track_hash else None
    if analysis is None:
        return web.json_response(
            {"error": "the running track has no analysis to match against"},
            status=409)
    track_file = Path(analysis.get("file") or "")
    if not track_file.is_file():
        return web.json_response(
            {"error": f"the file this track was analysed from "
                      f"({track_file or 'unknown'}) is not there any more — "
                      f"re-analyse it from the Library tab"}, status=409)
    # Where the show clock believed the room was when the phone started
    # listening: its position now, walked back by how long ago that was. A
    # trim that is still arriving counts as arrived, or it is added twice.
    expected_pos_s = conductor.clock.settled() \
        - (time.time() * 1000.0 - record_start_ms) / 1000.0
    if expected_pos_s < -autosync.MARGIN_S:
        return web.json_response(
            {"error": "the track changed while the phone was listening — "
                      "try again"}, status=409)
    try:
        result = await asyncio.to_thread(
            autosync.measure, wav, track_file, expected_pos_s)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=422)
    if result["confidence"] < autosync.MIN_CONFIDENCE:
        return web.json_response(
            {"error": "could not match what it heard against the song — "
                      "move the phone closer to the speaker and try again",
             "confidence": result["confidence"]}, status=422)
    delta_ms = result["delta_s"] * 1000.0
    applied = conductor.apply_sync(delta_ms)
    if applied.get("error"):
        return web.json_response(applied, status=409)
    return web.json_response({"ok": True,
                              "delta_ms": round(delta_ms, 1),
                              "confidence": result["confidence"],
                              "nudge_ms": applied["nudge_ms"]})


async def h_party_skip(request: web.Request) -> web.Response:
    """Transport for a running party: next track (+1) or previous (-1)."""
    body = await _json_body(request)
    try:
        step = int(body.get("step", 1))
    except (TypeError, ValueError):
        return web.json_response({"error": "step must be 1 or -1"}, status=400)
    result = _conductor().skip(step)
    return web.json_response(result, status=200 if result.get("ok") else 409)


async def h_show_stop(request: web.Request) -> web.Response:
    """Stop, and put the room back — into a scene if one was asked for.

    A stop takes an optional `scene`, and a running party's own end scene
    is used when the caller names none. Restoring is right when the show
    interrupted an evening; a scene is right when the show *was* the
    evening and what comes next is bedtime.
    """
    body = await _json_body(request)
    scene = _entity(body, key="scene", domain="scene") if body.get("scene") \
        else None
    if body.get("scene") and scene is None:
        return web.json_response(
            {"error": "scene must be a scene entity id, like "
                      "scene.good_night"}, status=400)
    result = await _conductor().stop(restore=True, scene=scene)
    return web.json_response({"scene": None, **result})


async def h_show_state(request: web.Request) -> web.Response:
    return web.json_response(_conductor().state)


async def h_show_party(request: web.Request) -> web.Response:
    """`bright.party_mode`, end to end: scan the folder, queue every
    analyzed track (shuffled), compile the next show while the current one
    plays, re-anchor per track."""
    body = await _json_body(request)
    if body.get("media_player") and _entity(body) is None:
        return web.json_response({"error": NOT_A_SPEAKER}, status=400)
    if body.get("end_scene") \
            and _entity(body, key="end_scene", domain="scene") is None:
        return web.json_response(
            {"error": "end_scene must be a scene entity id, like "
                      "scene.good_night"}, status=400)
    # A named party is a saved set of these same answers, and anything
    # given explicitly still wins over it — an automation that says
    # "Saturday Night, but on the kitchen speaker" means that.
    party = None
    wanted = str(body.get("party", "") or "").strip()
    if wanted:
        party = parties_store.get(wanted)
        if party is None:
            known = ", ".join(p["name"] for p in parties_store.load()) or "none"
            return web.json_response(
                {"error": f"no party called {wanted!r} — saved parties: "
                          f"{known}"}, status=404)
        given = {k: v for k, v in body.items() if v not in (None, "")}
        # A folder asked for is asked for instead of the songs the set names.
        if "folder" in given and not given.get("tracks"):
            party = {**party, "tracks": [], "versions": {}}
        body = {**party, **given}

    media_player = _entity(body) or calibration_store.best_entity()
    if media_player is None:
        return web.json_response(
            {"error": "no media_player given and none calibrated yet — "
                      "run the Calibrate tab first"},
            status=400)
    end_scene = _entity(body, key="end_scene", domain="scene") \
        if body.get("end_scene") else None
    # By id, serial or zone, so "keep it to the lounge" is one word.
    allow = {str(name) for name in body.get("fixtures") or []} or None
    if allow:
        named = {name.lower() for name in allow}
        allow |= {f["id"] for f in light_map.load()["fixtures"]
                  if str(f.get("zone") or "").lower() in named}
    folders = _music_folders()
    raw_folder = str(body.get("folder", "") or "")
    if raw_folder:
        # One folder was named for this party: it wins over the options, and
        # it has to be somewhere Home Assistant can serve from.
        chosen = _under_media(raw_folder)
        if chosen is None:
            return web.json_response({"error": "folder must live under /media"},
                                     status=400)
        folders = [chosen]
    # A playlist beats the folder. It is a choice of exact songs in an
    # exact order, and merging it with "everything in the folder" would
    # un-choose them. Tracks that have lost their analysis since the list
    # was made are skipped and NAMED, not silently dropped — a playlist
    # that quietly shrinks is how one missing file becomes "the party
    # skipped my song and I don't know why".
    playlist = [str(t) for t in (body.get("tracks") or [])
                if isinstance(t, str)]
    skipped: list[str] = []
    if playlist:
        queue = []
        for hash_hex in playlist:
            analyzed = await asyncio.to_thread(library.load_analysis, hash_hex)
            if analyzed is None:
                skipped.append(hash_hex[:8])
            else:
                queue.append(hash_hex)
        if not queue:
            return web.json_response(
                {"error": "none of the playlist's tracks are analyzed any "
                          "more — re-analyze them from the Library tab"},
                status=409)
        # A playlist's order IS the point; shuffle only when asked, and
        # the saved party's own flag decides (default off for playlists —
        # you ordered the songs, so the order is the request).
        if body.get("shuffle", False):
            random.shuffle(queue)
    else:
        tracks = await asyncio.to_thread(library.scan_all, folders)
        queue = [t["hash"] for t in tracks if t["analyzed"]]
        if not queue:
            where = " or ".join(str(f) for f in folders)
            return web.json_response(
                {"error": f"no analyzed tracks in {where} — run the Library "
                          "tab first"},
                status=409)
        if body.get("shuffle", True):
            random.shuffle(queue)

    mode = _options_from_env()["director_mode"]
    claude_writes = _claude_writes(mode)

    def preparer(hash_hex: str) -> None:
        if library.load_show(hash_hex) is not None:
            return  # already choreographed
        if not claude_writes:
            _show_to_play(hash_hex)
        else:
            try:
                director_build.build_show(
                    hash_hex, ENGINE.devices, ENGINE.source, mode,
                    claude_director.write_script)
            except Exception as exc:  # noqa: BLE001 — that track plays its floor show
                log.warning("party prepare failed for %s: %s", hash_hex[:8], exc)

    # Which show each song plays. A set may pin an older version per
    # song — "play the one I liked last month for this track" — and
    # anything unpinned plays whatever is live, which is what makes the
    # default the newest without anybody choosing it.
    pins = body.get("versions")
    pins = {str(k): str(v) for k, v in pins.items()} \
        if isinstance(pins, dict) else {}

    await _find_media_source()
    result = await _conductor().start_party(
        queue, media_player=media_player,
        loader=lambda h: _show_to_play(h, pins.get(h)),
        preparer=preparer, name=(party or {}).get("name"),
        end_scene=end_scene, allow=allow)
    if skipped and result.get("ok"):
        result["skipped_tracks"] = skipped
    status = 200 if result.get("ok") else 409
    return web.json_response(result, status=status)


# ---------------------------------------------------------------------------
# Manual — lights played by hand, on the song's own bars (the Manual tab)
# ---------------------------------------------------------------------------
def _live_cast(body: dict) -> list[dict]:
    """The bulbs a live gesture drives: the selection, or every reachable
    mapped bulb when nothing is named. Bulbs only — switches have their
    own verb (`/api/live/aux`), and a tapped rhythm on a relay is a
    clicking noise."""
    select = body.get("select") or {}
    ids = {str(x) for x in (select.get("ids") or [])}
    roles = {str(r).strip().casefold() for r in (select.get("roles") or [])}
    cast = []
    for fixture in _map_fixtures():
        if fixture.get("kind") != "lifx" or not fixture.get("reachable"):
            continue
        if (ids or roles) and not (
                fixture.get("id") in ids
                or str(fixture.get("role") or "").casefold() in roles):
            continue
        cast.append(fixture)
    # Map order (left to right), so a clip's colours travel the room the
    # way every compiled ordering does — a bulb's place in this list is
    # what picks its colour out of the palette.
    return sorted(cast, key=lambda f: (float(f.get("x", 0.5)),
                                       f.get("id", "")))


def _live_session_active() -> bool:
    state = _conductor().state
    return bool(state.get("active")) and state.get("status") == "manual"


NO_SESSION = ("start a Manual session first — that is what takes the "
              "snapshot Stop restores")

# How often a running session is told where the transport is. The phone
# extrapolates from `sync_payload` locally, so this is a correction, not
# a metronome — a frame per beat is the v1 mistake in a new place.
TRANSPORT_HEARTBEAT_S = 5.0


def _live() -> live_mod.LiveClips:
    global LIVE
    if LIVE is None:
        LIVE = live_mod.LiveClips(ENGINE)
        # Every clip transition the person did not press for — armed
        # counting in, a take flipping to looping — reaches the phone,
        # or its status is stale exactly while something is happening.
        LIVE.on_change = _live_broadcast_state
    return LIVE


async def _live_begin(body: dict) -> tuple[int, dict]:
    """Start a manual session, or say why not.

    Split from the route because the socket starts sessions too and a
    second copy of "is that track playable" is a second answer waiting
    to disagree with this one.
    """
    media_player = _entity(body) if body.get("media_player") else None
    hash_hex = str(body.get("track_hash", "") or "")
    media_content_id = None
    analysis = None
    title = "Manual session"
    if hash_hex:
        analysis = await asyncio.to_thread(library.load_analysis, hash_hex)
        if analysis is None:
            return 404, {"error": "track not analyzed — run the Library tab "
                                  "first"}
        await _find_media_source()
        media_content_id = conductor_mod.media_content_id_for(analysis)
        if media_content_id is None:
            return 409, {"error": "track is outside /media, so the player "
                                  "cannot be handed it"}
        if media_player is None:
            return 400, {"error": "pick a player to hear the track on — or "
                                  "clear the track to perform without music"}
        title = (analysis.get("tags") or {}).get("title") or hash_hex[:8]
    cast = _live_cast({})
    if not cast:
        return 409, {"error": "no reachable mapped bulbs — run Lab discovery "
                              "and the Light Map first"}
    result = await _conductor().start_manual(
        serials=[f["serial"] for f in cast], media_player=media_player,
        media_content_id=media_content_id, title=title,
        track_hash=hash_hex)
    if not result.get("ok"):
        return 409, result
    # After start_manual, never before: it stops whatever was running,
    # and that stop runs `before_stop`, which unbinds the transport and
    # clears the clips.
    lit = _live().begin(cast=cast, palette=_preview_palette(body),
                        respect_roles=body.get("respect_roles", True))
    _live_bind(analysis)
    return 200, {**result, "powered_on": lit,
                 "transport": _live().transport.sync_payload()}


def _live_bind(analysis: dict | None) -> None:
    """Give the session its grid: the track's, or a tapped one.

    A track the conductor is playing has beats, downbeats and an
    anchored `ShowClock`, which together are the only grid that follows
    a tempo that breathes. Everything else — no track, external music, a
    clock that never anchored because the play command failed — is
    tapped, and stays unbound until somebody taps three times.
    """
    transport = _live().transport
    if analysis and transport.bind_track(analysis, _conductor().clock):
        return
    transport.unbind()


async def h_live_start(request: web.Request) -> web.Response:
    status, result = await _live_begin(await _json_body(request))
    return web.json_response(result, status=status)


async def h_live_stop(request: web.Request) -> web.Response:
    # stop() runs the before_stop hook, which is the clips — one door.
    result = await _conductor().stop(restore=True)
    return web.json_response(result)


def _live_state() -> dict:
    """What every surface reads: the session, and what is looping."""
    return {"session": _conductor().state, "clips": _live().describe()}


def _live_state_event(**extra) -> dict:
    return {"ev": "state", **_live_state(), **extra}


def _live_transport_event() -> dict:
    return {"ev": "transport", **_live().transport.sync_payload()}


async def h_live_state(request: web.Request) -> web.Response:
    return web.json_response({**_live_state(),
                              "transport": _live().transport.sync_payload()})


async def h_live_pad(request: web.Request) -> web.Response:
    """Drop and flash: immediate, whole-selection, no schedule."""
    body = await _json_body(request)
    if not _live_session_active():
        return web.json_response({"error": NO_SESSION}, status=409)
    pad = str(body.get("pad", ""))
    try:
        cues = live_mod.pad_cues(_live_cast(body), pad, ENGINE.source)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(_live().fire_pad(cues, pad))


async def h_live_tap(request: web.Request) -> web.Response:
    """One bulb, struck now — the socket's `tap` over plain HTTP.

    The socket is what a phone plays through; this is what an
    automation, a curl or a browser with no websocket has. Same call
    underneath, so a tap here records into a recording clip exactly as a
    tap there does.
    """
    body = await _json_body(request)
    if not _live_session_active():
        return web.json_response({"error": NO_SESSION}, status=409)
    error = _live().tap(str(body.get("id", "")))
    if error:
        return web.json_response({"error": error}, status=400)
    return web.json_response({"ok": True})


# Two taps this close together are one hit: somebody struck two dots
# with two thumbs, and a touchscreen does not report them in the same
# millisecond. Well under what anyone hears as two events.
TAP_MERGE_S = 0.04


def _live_events(body: dict) -> tuple[list[dict], float]:
    """Taps off the wire, as loop events, plus when LOOP was pressed.

    A tap is `{"t": ms, "id": fixture}`; taps inside `TAP_MERGE_S` of
    each other become one event with both ids, because two thumbs on two
    dots are one hit. Times are re-based on the first tap, so a phone
    may send its own clock or offsets from the first and both mean the
    same loop.
    """
    raw: list[tuple[float, str]] = []
    for tap in (body.get("taps") or []):
        if not isinstance(tap, dict):
            continue
        try:
            at = float(tap.get("t", 0.0)) / 1000.0
        except (TypeError, ValueError):
            continue
        raw.append((at, str(tap.get("id", ""))))
    raw.sort(key=lambda pair: pair[0])
    first = raw[0][0] if raw else 0.0
    events: list[dict] = []
    for at, fixture_id in raw:
        at = round(at - first, 3)
        if events and at - events[-1]["t"] <= TAP_MERGE_S:
            if fixture_id not in events[-1]["ids"]:
                events[-1]["ids"].append(fixture_id)
            continue
        events.append({"t": at, "ids": [fixture_id]})
    pressed = _number(body, "pressed_ms", 0.0, 0.0, 120000.0) / 1000.0
    return events, max(0.0, pressed - first)



def _live_clip_from_taps(body: dict) -> tuple[int, dict]:
    """A whole rhythm in one POST, as a clip on the transport's grid.

    The HTTP fallback for a phone with no socket. Seconds become beats
    against the transport, and the press that ended the recording
    becomes the nearest clip length the model offers — the caller named
    a duration, and this is the bar count that duration meant.
    """
    session = _live()
    transport = session.transport
    if not transport.ready:
        return 409, {"error": "no tempo yet — tap the tempo, or start the "
                              "session on an analyzed track"}
    events, pressed_s = _live_events(body)
    if not events:
        return 400, {"error": "tap some lights first, then press LOOP"}
    beat_s = transport.beat_s
    played = pressed_s or (events[-1]["t"] + beat_s)
    wanted = max(1.0, played / (beat_s * transport.bar_beats))
    bars = min(live_mod.CLIP_BARS, key=lambda n: abs(n - wanted))
    try:
        started = session.add_clip(
            bars, _number(body, "quantize", 1.0, 0.0, 1.0),
            [{"beat": event["t"] / beat_s, "ids": event["ids"]}
             for event in events])
    except ValueError as exc:
        return 400, {"error": str(exc)}
    return 200, {"ok": True, **started}


async def h_live_loop(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if not _live_session_active():
        return web.json_response({"error": NO_SESSION}, status=409)
    status, result = _live_clip_from_taps(body)
    if result.get("ok"):
        result["clips"] = _live().describe()
    return web.json_response(result, status=status)


async def h_live_rec(request: web.Request) -> web.Response:
    """Arm a clip — it counts in and starts on the next bar line."""
    body = await _json_body(request)
    if not _live_session_active():
        return web.json_response({"error": NO_SESSION}, status=409)
    try:
        started = _live().arm_clip(
            _number(body, "bars", 1, 1, 8),
            _number(body, "quantize", 1.0, 0.0, 1.0))
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    return web.json_response({"ok": True, **started,
                              "clips": _live().describe()})


async def h_live_clip(request: web.Request) -> web.Response:
    """One clip, acted on: mute, unmute, clear, delete, record-enable."""
    body = await _json_body(request)
    try:
        clip_id = int(request.match_info["id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "not a clip id"}, status=400)
    action = (str(body.get("action", ""))
              if request.method == "POST" else "delete")
    done, error = await _live_clip_action(clip_id, action)
    if error:
        return web.json_response({"error": error}, status=400)
    return web.json_response({"ok": done, "clips": _live().describe()},
                             status=200 if done else 404)


async def _live_clip_action(clip_id: int, action: str) -> tuple[bool, str]:
    """One place both doors go through, or the socket and the HTTP route
    grow two answers to "what does clear do"."""
    session = _live()
    if action == "delete":
        return await session.delete_clip(clip_id), ""
    if action == "clear":
        return session.clear_clip(clip_id), ""
    if action in ("mute", "unmute"):
        return session.set_muted(clip_id, action == "mute"), ""
    if action in ("rec_enable", "rec_disable"):
        return session.set_rec_enabled(clip_id, action == "rec_enable"), ""
    return False, f"unknown clip action {action!r}"


async def _live_shot(body: dict) -> tuple[int, dict]:
    """One catalog effect, fired once for a few seconds — the Effects
    tab's "run it on the lights", as a gesture inside the session rather
    than a run that owns the room."""
    raw = body.get("effect")
    if isinstance(raw, dict):
        # A saved preset, whole: its selection, order and manners are the
        # part that took the ten minutes, so they ride along untouched.
        effect = raw
        effect_type = str(raw.get("type", ""))
    else:
        effect_type = str(body.get("type", ""))
        select = body.get("select") or {}
        effect = {"type": effect_type,
                  "name": str(body.get("label") or effect_type)[:40],
                  "select": {k: select.get(k)
                             for k in ("ids", "roles", "zones", "exclude")
                             if select.get(k)},
                  "params": body.get("params") or {},
                  "respect_roles": body.get("respect_roles", True)}
    if effect_type not in fx.CATALOG:
        return 400, {"error": f"unknown effect {effect_type!r}"}
    seconds = _number(body, "seconds", 8, 2, 30)
    fixtures = [f for f in _map_fixtures() if f.get("reachable")]
    try:
        rendered = await asyncio.to_thread(
            compiler.compile_preview, [effect], fixtures,
            grid=_preview_grid({**body, "duration_s": seconds}),
            duration_s=seconds, palette=_preview_palette(body),
            base_brightness=0.0, source=ENGINE.source)
    except fx.EffectError as exc:
        return 400, {"error": str(exc)}
    if rendered["over_budget"]:
        return 422, {"error": "that would exceed the bulbs' message ceiling "
                              "— slow it down or narrow the selection"}
    if not rendered["cues"]:
        return 409, {"error": "that effect drives no lights — check the "
                              "selection"}
    return 200, _live().fire(rendered["cues"], label=effect_type)


async def h_live_effect(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if not _live_session_active():
        return web.json_response({"error": NO_SESSION}, status=409)
    status, result = await _live_shot(body)
    return web.json_response(result, status=status)


async def _live_aux(body: dict) -> tuple[int, dict]:
    """Party lights and lasers, by hand: on or off, right now."""
    role = str(body.get("role", "")).strip().casefold()
    state = "on" if body.get("state") == "on" else "off"
    entities = [f.get("entity_id") for f in _map_fixtures()
                if f.get("kind") != "lifx"
                and str(f.get("role") or "").casefold() == role
                and f.get("entity_id")]
    if not entities:
        return 404, {"error": f"no {role or 'aux'} lights on the map"}
    result = await _conductor().switch_now(entities, state == "on")
    if result.get("error"):
        return 502, {"error": result["error"]}
    return 200, {"ok": True, "entities": entities, "state": state}


async def h_live_aux(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if not _live_session_active():
        return web.json_response({"error": NO_SESSION}, status=409)
    status, result = await _live_aux(body)
    return web.json_response(result, status=status)


# -- the socket -------------------------------------------------------------
# Manual mode is played, so its wire is a socket. v1 spent an HTTP round
# trip on every gesture — through ingress, from a phone, over wifi — and
# a person tapping sixteenths was opening requests faster than they
# finished: the commands backed up and the room fell behind the hand.
# One socket, JSON frames, and nothing on this loop awaits anything slow:
# a dispatch is a synchronous `send_live` or a task, never an await, or
# the next frame waits behind the last one's packets and we are back
# where we started.
LIVE_SOCKETS: set = set()


async def _live_send(ws: web.WebSocketResponse, event: dict) -> None:
    try:
        await ws.send_json(event)
    except (ConnectionResetError, RuntimeError):
        pass  # the phone went; the gesture is over either way


def _live_push(event: dict) -> None:
    """Tell every open phone. Fire-and-forget by design: a push is news
    about something that has already happened, and a slow socket must
    not hold up the clip task that produced it."""
    if not LIVE_SOCKETS:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return  # nothing to send from; the next poll carries the state
    for ws in list(LIVE_SOCKETS):
        loop.create_task(_live_send(ws, event))


def _live_broadcast_state() -> None:
    _live_push(_live_state_event())


async def _live_deferred(ws: web.WebSocketResponse, body: dict,
                         work) -> None:
    """Run one slow op off the socket loop, and report only a refusal.

    A shot renders a whole effect and an aux press is an HTTP call into
    Core; both are far too slow to hold a frame behind. A success says
    nothing — the answer is the room — and a refusal is a sentence.
    """
    try:
        _, result = await work(body)
    except Exception as exc:  # noqa: BLE001 — one gesture, not the socket
        result = {"error": str(exc)}
    if result.get("error"):
        await _live_send(ws, {"ev": "error", "message": result["error"]})


# Every op the socket answers. Checked BEFORE the session gate, or an op
# nobody implements is answered "start a Manual session first" and sends
# somebody to press Start about a typo.
LIVE_OPS = ("tap", "pad", "tempo_tap", "downbeat", "rec", "clip", "loop",
            "shot", "aux")


async def _live_op(ws: web.WebSocketResponse, op: dict) -> dict | None:
    """One frame in, at most one frame out. None means "no reply owed"."""
    verb = str(op.get("op", ""))
    if verb == "hello":
        await _live_send(ws, _live_state_event())
        return _live_transport_event()
    if verb == "start":
        _, result = await _live_begin(op)
        if result.get("error"):
            return {"ev": "error", "message": result["error"]}
        # A session whose music did not start still starts, and the
        # sentence saying so rides the state rather than being dropped.
        await _live_send(ws, _live_state_event(
            **({"warning": result["warning"]} if result.get("warning")
               else {})))
        return _live_transport_event()
    if verb == "stop":
        await _conductor().stop(restore=True)
        return _live_state_event()
    if verb not in LIVE_OPS:
        return {"ev": "error", "message": f"unknown op {verb!r}"}
    if not _live_session_active():
        return {"ev": "error", "message": NO_SESSION}
    if verb == "tap":
        # No success reply, ever: the answer to a tap is the bulb, and a
        # frame per tap is the round trip this socket exists to end.
        error = _live().tap(str(op.get("id", "")))
        return {"ev": "error", "message": error} if error else None
    if verb == "pad":
        pad = str(op.get("pad", ""))
        try:
            cues = live_mod.pad_cues(_live_cast({}), pad, ENGINE.source)
        except ValueError as exc:
            return {"ev": "error", "message": str(exc)}
        _live().fire_pad(cues, pad)
        return None
    if verb == "tempo_tap":
        _live().transport.tap()
        return _live_transport_event()
    if verb == "downbeat":
        _live().transport.mark_downbeat()
        return _live_transport_event()
    # The three ops below answer with nothing, and the `{ev: "state"}`
    # the change itself pushes is the answer. Replying AND pushing sends
    # the same frame twice to the phone that asked and once to every
    # other one — two answers to "what are the clips now", arriving in
    # an order nobody controls.
    if verb == "rec":
        try:
            _live().arm_clip(_number(op, "bars", 1, 1, 8),
                             _number(op, "quantize", 1.0, 0.0, 1.0))
        except ValueError as exc:
            return {"ev": "error", "message": str(exc)}
        return None
    if verb == "clip":
        try:
            clip_id = int(op.get("id"))
        except (TypeError, ValueError):
            return {"ev": "error", "message": "not a clip id"}
        action = str(op.get("action", ""))
        done, error = await _live_clip_action(clip_id, action)
        if error:
            return {"ev": "error", "message": error}
        if not done:
            # Nothing changed, so nothing was pushed: a phone left
            # waiting on a frame that is not coming is worse than being
            # told the clip has gone.
            return {"ev": "error", "message": f"no clip {clip_id}"}
        return None
    if verb == "loop":
        _, result = _live_clip_from_taps(op)
        if result.get("error"):
            return {"ev": "error", "message": result["error"]}
        return None
    if verb == "shot":
        ids = [str(x) for x in (op.get("ids") or [])]
        asyncio.create_task(_live_deferred(
            ws, {**op, "select": {"ids": ids} if ids else {}}, _live_shot))
        return None
    if verb == "aux":
        asyncio.create_task(_live_deferred(ws, op, _live_aux))
        return None
    # Reachable only if LIVE_OPS and the branches above disagree, which
    # is the drift this line exists to answer rather than drop.
    return {"ev": "error", "message": f"unknown op {verb!r}"}


async def _live_heartbeat(ws: web.WebSocketResponse) -> None:
    """Where the transport is, every few seconds, while a session runs.

    The phone runs its own playhead off `sync_payload`'s `server_now`
    and `beat_s`; this is what stops that estimate walking away from the
    room over a long set, and what carries a tempo somebody changed on
    another phone.
    """
    while not ws.closed:
        await asyncio.sleep(TRANSPORT_HEARTBEAT_S)
        if _live_session_active() and _live().transport.ready:
            await _live_send(ws, _live_transport_event())


async def h_live_ws(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    LIVE_SOCKETS.add(ws)
    beat = asyncio.create_task(_live_heartbeat(ws))
    try:
        async for msg in ws:
            if msg.type is not web.WSMsgType.TEXT:
                continue
            try:
                op = json.loads(msg.data)
            except (ValueError, TypeError):
                op = None
            if not isinstance(op, dict):
                await _live_send(ws, {"ev": "error",
                                      "message": "not a JSON op"})
                continue
            try:
                reply = await _live_op(ws, op)
            except Exception as exc:  # noqa: BLE001 — one op, not the session
                log.warning("live op failed: %s", exc)
                reply = {"ev": "error", "message": str(exc)}
            if reply is not None:
                await _live_send(ws, reply)
    finally:
        LIVE_SOCKETS.discard(ws)
        beat.cancel()
    return ws


# ---------------------------------------------------------------------------
# Calibration — how long the speaker takes, measured, never configured
# ---------------------------------------------------------------------------
REFERENCE_WAV = MEDIA_DIR / "bright" / "calibration.wav"
# The same click track as the add-on wrote it under its earlier spelling
# (BRigt, through 0.8.4). It is left on disk — /media is the person's — but
# it is a calibration sound, not a song, so a folder holding it lists no
# "calibration" track.
LEGACY_REFERENCE_WAV = MEDIA_DIR / "brigt" / "calibration.wav"
library.exclude_files([REFERENCE_WAV, LEGACY_REFERENCE_WAV])
# What media_player.play_media is handed for the file above (HA maps the
# /media mount to the local media source).
REFERENCE_RELATIVE = "bright/calibration.wav"


def reference_media_id() -> str:
    """The click track's media id, with whatever source id discovery has
    learned. A function and not a constant because the id is a fact about
    the user's configuration.yaml, and constants cannot be corrected."""
    return media_source.build(media_source.current_id(), REFERENCE_RELATIVE)

# The position-reliability check that runs while the reference plays,
# keyed by entity. In memory: it describes the run in progress.
_POSITION_CHECKS: dict[str, dict] = {}


def _ensure_reference() -> str | None:
    """None once the click track is on disk, or the sentence to send back.

    This is the failure that shipped. /media belongs to root on a Home
    Assistant install and this panel runs as the `bright` user, so
    `mkdir("/media/bright")` raised PermissionError, aiohttp turned that into
    a bare `500 Internal Server Error` with no body, and the wizard could
    only report `HTTP 500` — about a folder, in a message that never named
    it. run.sh creates the folder as root and hands it over now; if the
    write still cannot happen, this is what says so.
    """
    try:
        reference.ensure(REFERENCE_WAV)
    except OSError as exc:
        log.error("cannot write the click track to %s: %s", REFERENCE_WAV, exc)
        return (f"could not write the click track to {REFERENCE_WAV}: "
                f"{exc.strerror or exc}. BRight creates that folder at startup "
                f"and writes it as the 'bright' user — restart the add-on, and "
                f"check that Home Assistant's media folder exists.")
    return None


async def h_cal_reference(request: web.Request) -> web.Response:
    error = await asyncio.to_thread(_ensure_reference)
    if error:
        return web.json_response({"error": error}, status=500)
    # The file is on disk, so now it can be used as the probe that finds
    # which of Core's media sources actually is our /media. This is the
    # first thing the calibration wizard does, which makes it the right
    # place to learn the id everything else will build with.
    await media_source.ensure()
    return web.json_response({
        **reference.describe(),
        "media_content_id": reference_media_id(),
        "media_source": media_source.state(),
    })


async def h_playback_check(request: web.Request) -> web.Response:
    """Why nothing is playing, one link of the chain at a time.

    Defaults to the click track because that is the file BRight controls
    end to end — if this cannot play, nothing else was ever going to, and
    the answer is about the house rather than about the music.
    """
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)

    media_id = str(body.get("media_content_id", "") or "")
    path = None
    expected = None
    if not media_id:
        error = await asyncio.to_thread(_ensure_reference)
        if error:
            return web.json_response({"error": error}, status=500)
        await media_source.ensure()
        media_id = reference_media_id()
        path = REFERENCE_WAV
        expected = reference.expected_size()
    # A caller-supplied media id is deliberately NOT turned into a path.
    # The file step exists for the click track, whose path is ours; for
    # anything else Home Assistant's own resolve step answers "is the file
    # there" better than a stat does, and a media id is not always a local
    # file at all. Statting one meant a path expression built from the
    # request, in the one handler people reach for when something is
    # already wrong.

    result = await playback_check.check(entity_id, media_id, path=path,
                                        expected_size=expected)
    # 200 either way: the report IS the answer, and a non-2xx would send the
    # page down its error path with the diagnosis in it.
    return web.json_response(result)


async def h_media_source(request: web.Request) -> web.Response:
    """Which media source BRight is building ids with, and what else Core
    has. Read by the Lab tab so a mismatch is legible before anything is
    played rather than after a speaker sits silent."""
    return web.json_response(media_source.state())


async def h_media_rediscover(request: web.Request) -> web.Response:
    """Look again. This is the button somebody presses after editing
    `media_dirs` and restarting Core — a cached wrong answer must never be
    something you have to restart the add-on to clear."""
    error = await asyncio.to_thread(_ensure_reference)
    if error:
        return web.json_response({"error": error}, status=500)
    return web.json_response(await media_source.discover(force=True))


async def h_cal_stop(request: web.Request) -> web.Response:
    """Silence the click track.

    The reference is 13 seconds long, and thirteen seconds is a long time
    in a quiet house at midnight with no way to end it — the wizard could
    start a sound and could not stop one. Also what the Party and Shows
    stops now do for their own music, offered here for the one player the
    wizard is pointed at.
    """
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)
    result = await asyncio.to_thread(ha_client.media_stop, entity_id)
    if isinstance(result, dict) and result.get("error"):
        return web.json_response(
            {"error": f"could not stop {entity_id}: {result['error']}"},
            status=409)
    return web.json_response({"stopped": entity_id})


async def h_cal_profile_delete(request: web.Request) -> web.Response:
    """Remove a calibrated player that is no longer used.

    Not an archive: `best_entity` picks from these profiles, so a stale
    one is a candidate for every show that names no speaker. Deleting is
    cheap to reverse — calibration is a measurement, and re-taking it is
    a minute in the wizard.
    """
    entity_id = request.match_info["entity"]
    try:
        removed = await asyncio.to_thread(calibration_store.remove, entity_id)
    except ValueError:
        return web.json_response({"error": "not an entity id"}, status=400)
    if not removed:
        return web.json_response(
            {"error": f"{entity_id} has no calibration to delete"},
            status=404)
    return web.json_response(
        {"deleted": entity_id,
         "profiles": await asyncio.to_thread(calibration_store.all_profiles)})


async def h_cal_ping(request: web.Request) -> web.Response:
    """The phone's clock and ours differ; a few of these round trips let
    the wizard page estimate the offset (server minus client, from the
    lowest-RTT exchange)."""
    return web.json_response({"server_epoch_ms": time.time() * 1000.0})


async def _position_check(entity_id: str) -> dict:
    """Poll the player's reported position while the reference plays —
    the drift corrector may only trust players this proved."""
    samples, positions = [], []
    for _ in range(6):
        await asyncio.sleep(2.0)
        snapshot = await asyncio.to_thread(ha_client.position_snapshot, entity_id)
        samples.append(snapshot)
        where = ha_client.position_now(snapshot)
        if where is not None:
            positions.append(where)
    increases = sum(1 for a, b in zip(positions, positions[1:]) if b > a)
    result = {
        "reliable": len(positions) >= 4 and increases >= 2,
        "reports_position": any(
            isinstance(s.get("media_position"), (int, float)) for s in samples),
        "samples": len(positions),
        # Not about drift at all — this poll is already watching the player
        # while the click track should be audible, so it is the one thing in
        # a position to answer "did the speaker actually play". A wizard that
        # heard nothing has two very different explanations and they need
        # different sentences.
        "ever_playing": any(
            s.get("state") in playback_check.PLAYING_STATES for s in samples),
        "states": sorted({str(s.get("state")) for s in samples}),
    }
    _POSITION_CHECKS[entity_id] = result
    return result


async def h_cal_play(request: web.Request) -> web.Response:
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)
    error = await asyncio.to_thread(_ensure_reference)
    if error:
        return web.json_response({"error": error}, status=500)
    _POSITION_CHECKS.pop(entity_id, None)
    play_epoch_ms = time.time() * 1000.0
    result = await asyncio.to_thread(
        ha_client.play_media, entity_id, reference_media_id())
    if isinstance(result, dict) and result.get("error"):
        # Name what was asked for. Home Assistant answers a media it cannot
        # resolve with its own HTTP 500, which arrives here as a string and
        # reached the wizard as "HTTP 500" — a number about somebody else's
        # request, which is how this looked like a panel crash.
        return web.json_response({
            "error": f"Home Assistant would not play the click track on "
                     f"{entity_id}: {result['error']}. It was asked for "
                     f"{reference_media_id()}, which is {REFERENCE_WAV} in the "
                     f"add-on.",
        }, status=502)
    jobs.start(f"position-check:{entity_id}",
               lambda: _position_check(entity_id))
    return web.json_response({"play_epoch_ms": play_epoch_ms})


async def h_cal_analyze(request: web.Request) -> web.Response:
    """The wizard's recording, correlated. The page has already mapped its
    record-start moment onto OUR clock (via /api/calibrate/ping), so the
    arithmetic here never compares two different clocks."""
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)
    try:
        record_start_ms = float(body["record_start_epoch_ms"])
        play_epoch_ms = float(body["play_epoch_ms"])
        wav = base64.b64decode(str(body["wav_b64"]))
    except (KeyError, ValueError, TypeError):
        return web.json_response({"error": "missing recording fields"},
                                 status=400)
    try:
        estimate = await asyncio.to_thread(correlate.estimate_offset, wav)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=422)
    if estimate["confidence"] < correlate.MIN_CONFIDENCE:
        # "Move the phone closer" is the wrong advice — and infuriating —
        # when the speaker never made a sound. The position poll ran through
        # the same seconds the phone was listening, so it knows which of the
        # two happened.
        watched = _POSITION_CHECKS.get(entity_id) or {}
        if watched.get("ever_playing") is False:
            return web.json_response({
                "error": f"{entity_id} never started playing, so there was "
                         f"nothing for the phone to hear "
                         f"(it stayed {', '.join(watched.get('states') or ['idle'])}). "
                         f"Press Test playback to find out why.",
                "confidence": estimate["confidence"],
                "never_played": True,
            }, status=422)
        return web.json_response({
            "error": "could not hear the clicks clearly — move the phone "
                     "closer to the speaker, raise the volume, and try again",
            "confidence": estimate["confidence"],
        }, status=422)

    audible_epoch_ms = record_start_ms + estimate["lag_s"] * 1000.0
    offset_ms = audible_epoch_ms - play_epoch_ms
    if not -500.0 <= offset_ms <= 30000.0:
        return web.json_response({
            "error": f"measured {offset_ms:.0f}ms, which is not a plausible "
                     "speaker latency — was the right speaker playing?",
        }, status=422)
    profile = calibration_store.add_run(
        entity_id, offset_ms, method="mic",
        confidence=estimate["confidence"],
        position_attr=_POSITION_CHECKS.get(entity_id))
    return web.json_response({"measured_offset_ms": round(offset_ms, 1),
                              "profile": profile})


async def h_cal_taps(request: web.Request) -> web.Response:
    """The fallback: the person taps along with the clicks. Reaction time
    rides in (roughly +100ms), which is why the mic path is the default
    and this one says what it is in the stored method."""
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)
    try:
        play_epoch_ms = float(body["play_epoch_ms"])
        taps = sorted(float(t) for t in body["taps_epoch_ms"])
    except (KeyError, ValueError, TypeError):
        return web.json_response({"error": "missing tap fields"}, status=400)
    clicks = reference.CLICK_TIMES_S
    if len(taps) < 4:
        return web.json_response(
            {"error": "need at least 4 taps to average out reaction time"},
            status=422)
    pairs = min(len(taps), len(clicks))
    offsets = sorted(
        taps[i] - play_epoch_ms - clicks[i] * 1000.0 for i in range(pairs))
    offset_ms = offsets[len(offsets) // 2]
    spread = offsets[-1] - offsets[0]
    if spread > 700.0:
        watched = _POSITION_CHECKS.get(entity_id) or {}
        if watched.get("ever_playing") is False:
            return web.json_response(
                {"error": f"{entity_id} never started playing, so those taps "
                          f"were not on anything. Press Test playback to find "
                          f"out why.",
                 "never_played": True},
                status=422)
        return web.json_response(
            {"error": f"taps disagree by {spread:.0f}ms — try again, one "
                      "tap per click"},
            status=422)
    profile = calibration_store.add_run(
        entity_id, offset_ms, method="taps",
        position_attr=_POSITION_CHECKS.get(entity_id))
    return web.json_response({"measured_offset_ms": round(offset_ms, 1),
                              "profile": profile})


async def h_cal_manual(request: web.Request) -> web.Response:
    """Type the delay in and get on with it.

    Everything downstream is gated on a calibration profile — a show
    refuses to start without one, which is right, because a show whose
    offset nobody measured lands its cues somewhere unknowable. But it also
    means one broken step (a speaker that will not play the click track)
    takes the whole add-on with it, and that is not a gate, it is a brick.

    So: a profile a person typed, recorded as `method: "manual"` so the
    stored record never claims to have been measured. 0 is a perfectly good
    answer for a wired speaker, and the Shows tab works the moment it exists.
    """
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)
    try:
        offset_ms = float(body["offset_ms"])
    except (KeyError, TypeError, ValueError):
        return web.json_response({"error": "offset_ms must be a number"},
                                 status=400)
    if not -2000.0 <= offset_ms <= 10000.0:
        return web.json_response(
            {"error": "offset_ms must be between -2000 and 10000 — a speaker "
                      "delay outside that is a different problem"},
            status=400)
    profile = calibration_store.add_run(entity_id, offset_ms, method="manual")
    return web.json_response({"profile": profile})


async def h_cal_adjust(request: web.Request) -> web.Response:
    body = await _json_body(request)
    entity_id = _entity(body)
    if entity_id is None:
        return web.json_response({"error": "media_player entity required"},
                                 status=400)
    try:
        adjust_ms = float(body.get("adjust_ms", 0))
    except (ValueError, TypeError):
        return web.json_response({"error": "adjust_ms must be a number"},
                                 status=400)
    profile = calibration_store.set_adjust(entity_id,
                                           max(-2000.0, min(2000.0, adjust_ms)))
    return web.json_response({"profile": profile})


_SPEAKER_NAMES: dict[str, str] = {}
# Home Assistant's registries, for naming a speaker whose own name is a
# model and an id: read at most every few minutes, the last answer kept.
_SPEAKER_REGISTRY: dict = {"at": 0.0, "areas": [], "devices": [],
                           "entities": []}
_SPEAKER_REGISTRY_TTL_S = 300.0

# A word that is an identifier rather than a name: a MAC or an IP address,
# or a run of letters and digits (separators aside) that is hex of six or
# more with two digits in it, or eight or more with three digits.
_MAC_RE = re.compile(r"^[0-9a-f]{2}([:-][0-9a-f]{2}){3,}$", re.I)
_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?$")


def _id_word(word: str) -> bool:
    if _MAC_RE.match(word) or _IP_RE.match(word):
        return True
    bare = re.sub(r"[_:.\-]", "", word)
    if not bare.isalnum() or not bare.isascii():
        return False
    digits = sum(ch.isdigit() for ch in bare)
    hexish = all(ch in "0123456789abcdefABCDEF" for ch in bare)
    return (len(bare) >= 6 and hexish and digits >= 2) or \
        (len(bare) >= 8 and digits >= 3)


def _name_words(name: str) -> list[str]:
    return [w for w in re.split(r"[\s()\[\]{},;/]+", name or "") if w]


def _is_technical(name: str) -> bool:
    """True when a speaker's name carries an identifier (a serial, a MAC)."""
    return any(_id_word(w) for w in _name_words(name))


def _without_ids(name: str) -> str:
    return " ".join(w for w in _name_words(name) if not _id_word(w)).strip()


def _id_words(entity_id: str) -> str:
    """The entity id after the dot, read as words: a speaker nobody named."""
    words = str(entity_id).split(".", 1)[-1].replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def _is_id_label(entity_id: str, label: str | None) -> bool:
    """Whether `label` is only the entity id after the dot read as words,
    which is what `_speaker_labels` falls back to when no name is known."""
    words = _id_words(entity_id)
    said = str(label or "").strip().casefold()
    return not said or said in {words.casefold(),
                                _without_ids(words).casefold()}


def _speaker_labels(profiles: list[dict], names: dict[str, str],
                    areas: list, devices: list, entities: list) -> dict:
    """entity id -> the name a person gave the speaker, or where it is.

    A speaker Home Assistant names by its model and serial ("Speaker
    RINCON_…") is named by what somebody gave it instead: the entity's or
    the device's own name, another speaker entity on the same device (Music
    Assistant's player for it), or the room it is in. Only a name that
    carries an identifier is replaced; every other name is kept as given.
    """
    area_name = {a.get("area_id"): str(a.get("name") or "").strip()
                 for a in areas}
    device_by_id = {d.get("id"): d for d in devices}
    entity_by_id = {e.get("entity_id"): e for e in entities}
    on_device: dict = {}
    for entity in entities:
        eid = str(entity.get("entity_id") or "")
        if eid.startswith("media_player.") and entity.get("device_id"):
            on_device.setdefault(entity["device_id"], []).append(eid)
    labels: dict[str, str] = {}
    plain: dict[str, str] = {}
    for profile in profiles:
        eid = profile.get("entity_id") or ""
        given = names.get(eid) or _id_words(eid)
        if not _is_technical(given):
            labels[eid] = given
            continue
        entity = entity_by_id.get(eid) or {}
        device = device_by_id.get(entity.get("device_id")) or {}
        candidates = [entity.get("name"), device.get("name_by_user")]
        candidates += [names.get(other) for other in
                       on_device.get(entity.get("device_id"), [])
                       if other != eid]
        chosen = next((str(c).strip() for c in candidates
                       if c and str(c).strip() and not _is_technical(str(c))),
                      "")
        stripped = _without_ids(given)
        if not chosen:
            chosen = (area_name.get(entity.get("area_id"))
                      or area_name.get(device.get("area_id")) or "")
            if chosen:
                plain[eid] = stripped
        labels[eid] = chosen or stripped or given
    # Two speakers in one room are told apart by what they are.
    seen: dict[str, int] = {}
    for label in labels.values():
        seen[label] = seen.get(label, 0) + 1
    for eid, model in plain.items():
        if seen.get(labels[eid], 0) > 1 and model:
            labels[eid] = f"{labels[eid]} ({model})"
    return labels


async def _speaker_registry() -> dict:
    # 0.0 is "never read", which the monotonic clock is close to right after
    # the machine boots.
    if _SPEAKER_REGISTRY["at"] and \
            time.monotonic() - _SPEAKER_REGISTRY["at"] < _SPEAKER_REGISTRY_TTL_S:
        return _SPEAKER_REGISTRY
    areas, devices, entities = await asyncio.gather(
        ha_ws.command({"type": "config/area_registry/list"}, timeout=2.0),
        ha_ws.command({"type": "config/device_registry/list"}, timeout=2.0),
        ha_ws.command({"type": "config/entity_registry/list"}, timeout=2.0))
    if not any("error" in r for r in (areas, devices, entities)):
        _SPEAKER_REGISTRY.update({
            "at": time.monotonic(),
            "areas": areas.get("result") or [],
            "devices": devices.get("result") or [],
            "entities": entities.get("result") or []})
    return _SPEAKER_REGISTRY


# What a speaker is in Home Assistant's registry, kept on its calibration
# while it is there so the speaker can be recognised after it comes back
# under another entity id. The registry entry's own `id` survives a rename;
# `unique_id` with `platform` survives a re-add by the same integration;
# `device_id` is the box on the shelf.
_IDENTITY_KEYS = ("id", "unique_id", "platform", "device_id")


def _speaker_identity(entity_id: str, name: str | None,
                      entity_by_id: dict) -> dict:
    entry = entity_by_id.get(entity_id) or {}
    identity = {key: entry[key] for key in _IDENTITY_KEYS if entry.get(key)}
    if name:
        identity["name"] = name
    return identity


def _id_stem(entity_id: str) -> str:
    """`media_player.lounge_2` -> `lounge`: Home Assistant numbers a second
    entity that wants a taken id, so a re-added speaker is its old id plus
    a number."""
    return re.sub(r"_\d+$", "", str(entity_id).split(".", 1)[-1])


def _likely_replacement(entity_id: str, identity: dict,
                        candidates: list[dict]) -> tuple[dict, str] | None:
    """The one speaker in Home Assistant that is most likely the gone one.

    Decided from the registry, strongest evidence first: the same registry
    entry or the same integration's own id (renamed), the same device, the
    same name, the same entity id less the number Home Assistant adds on a
    re-add, and last the only speaker from the same integration. Each test narrows the ones the stronger test left; two
    equally likely speakers are no answer, because the person is then
    asked to calibrate rather than shown a guess.
    """
    name = str(identity.get("name") or "").strip().casefold()
    stem = _id_stem(entity_id)
    tests = (
        ("same", lambda c: (identity.get("id") and c.get("id") == identity["id"])
            or (identity.get("unique_id") and identity.get("platform")
                and c.get("unique_id") == identity["unique_id"]
                and c.get("platform") == identity["platform"])),
        ("device", lambda c: bool(identity.get("device_id"))
            and c.get("device_id") == identity["device_id"]),
        ("name", lambda c: bool(name) and str(c.get("name") or "")
            .strip().casefold() == name),
        ("renumbered", lambda c: _id_stem(c["entity_id"]) == stem),
        ("platform", lambda c: bool(identity.get("platform"))
            and c.get("platform") == identity["platform"]),
    )
    pool, why = candidates, None
    for reason, test in tests:
        hits = [c for c in pool if test(c)]
        if not hits:
            continue
        why = why or reason
        pool = hits
        if len(pool) == 1:
            return pool[0], why
    return None


async def _speaker_profiles() -> list[dict]:
    """Every calibration with its speaker's name and, once Home Assistant
    answered, whether the speaker is still there and what replaced it."""
    profiles = calibration_store.all_profiles()
    # The speaker's own name beside its id, so a picker reads as a room and
    # not an entity. Best effort and never a wait: Shows, Party and
    # Calibrate all draw from this, so the lookup gets two seconds, and the
    # last names it got are used when Home Assistant is slow or away.
    states, error = await ha_client.async_states_or_error(
        "media_player", timeout=2.0)
    if not error:
        _SPEAKER_NAMES.clear()
        _SPEAKER_NAMES.update(
            {s.get("entity_id"): (s.get("attributes") or {}).get("friendly_name")
             for s in states
             if (s.get("attributes") or {}).get("friendly_name")})
    # Whether Home Assistant still has the speaker, said only when it was
    # asked and answered: a calibration outlives the speaker it measured,
    # and Shows and Party must not preselect one that is gone.
    here = None if error else {s.get("entity_id") for s in states}
    gone = [p for p in profiles
            if here is not None and p.get("entity_id") not in here]
    # The registry is read when a name needs it, when a speaker is gone (to
    # find the one that replaced it), and once per speaker to remember what
    # it is while it is still here.
    registry = _SPEAKER_REGISTRY
    if gone or any(_is_technical(_SPEAKER_NAMES.get(p.get("entity_id"))
                                 or str(p.get("entity_id") or ""))
                   or (here is not None and not p.get("identity"))
                   for p in profiles):
        registry = await _speaker_registry()
    entity_by_id = {e.get("entity_id"): e for e in registry["entities"]}
    calibrated = {p.get("entity_id") for p in profiles}
    others = sorted(here - calibrated) if gone else []
    # A gone speaker is named by what it was called while it was here.
    names = {p.get("entity_id"): (p.get("identity") or {}).get("name")
             for p in gone if (p.get("identity") or {}).get("name")}
    names.update(_SPEAKER_NAMES)
    labels = _speaker_labels(
        profiles + [{"entity_id": eid} for eid in others], names,
        registry["areas"], registry["devices"], registry["entities"])
    candidates = [dict(_speaker_identity(eid, labels.get(eid), entity_by_id),
                       entity_id=eid) for eid in others]
    for profile in profiles:
        eid = profile.get("entity_id")
        label = labels.get(eid)
        if label:
            profile["name"] = label
        if here is None:
            continue
        profile["present"] = eid in here
        if profile["present"]:
            if registry["at"]:
                identity = _speaker_identity(eid, _SPEAKER_NAMES.get(eid),
                                             entity_by_id)
                if identity != profile.get("identity"):
                    await asyncio.to_thread(calibration_store.set_identity,
                                            eid, identity)
            continue
        # A gone speaker is named only by a name it was given. With none
        # kept, the label is its entity id read as words, and that is no
        # name anybody gave it: the panel reads the entity id itself.
        if not names.get(eid) and _is_id_label(eid, profile.get("name")):
            profile.pop("name", None)
        identity = dict(profile.get("identity") or {})
        # Still in the registry but not running (disabled, its integration
        # failed to load): what the registry says it is beats nothing.
        for key, value in _speaker_identity(eid, None, entity_by_id).items():
            identity.setdefault(key, value)
        match = _likely_replacement(eid, identity, candidates)
        if match:
            found, why = match
            profile["replacement"] = {"entity_id": found["entity_id"],
                                      "name": labels.get(found["entity_id"])
                                      or found["entity_id"],
                                      "why": why}
    for profile in profiles:
        profile.pop("identity", None)
    return profiles


# Why a speaker is thought to have replaced the gone one, said only where it
# is a plain fact about the speaker. A match on the entity id less Home
# Assistant's number (`renumbered`) is said with no reason: put as a sentence
# it claimed how Home Assistant had added the speaker, which nobody saw.
_MATCH_WHY = {
    "same": "Home Assistant has it as the same speaker under a new name",
    "device": "it is on the same device",
    "name": "it has the same name",
    "platform": "it is the only other speaker from the same integration",
}


def _can_play(profiles: list[dict]) -> dict:
    """Whether a show started without naming a speaker has one to play on,
    and if not why, which speaker went and which looks like the same one.

    `can_play` is None while Home Assistant has not answered: "I could not
    ask" is never "the speaker is gone"."""
    answer = {"can_play": True, "cannot_play_reason": None,
              "missing_speaker": None, "replacement": None}
    newest = calibration_store.newest(profiles)
    if newest is None:
        return {**answer, "can_play": False,
                "cannot_play_reason": "No speaker is calibrated yet. "
                "Calibrating one takes a minute."}
    if "present" not in newest:
        return {**answer, "can_play": None,
                "cannot_play_reason": "Home Assistant did not answer, so "
                "BRight cannot tell whether its speaker is there."}
    if newest["present"]:
        return answer
    gone = newest["entity_id"]
    gone_name = newest.get("name") or _id_words(gone)
    match = newest.get("replacement")
    other = calibration_store.newest([p for p in profiles if p.get("present")])
    if match:
        why = _MATCH_WHY.get(match["why"])
        then = (f"{match['name']} looks like the same speaker"
                f"{': ' + why if why else ''}.")
    elif other:
        # Said with what ends it for good: the default stays the speaker
        # measured last, so picking the other one is for this time only.
        then = (f"{other['name']} is calibrated too: pick it, or delete the "
                f"calibration of {gone_name} on Calibrate and BRight uses "
                f"{other['name']} by itself.")
    else:
        then = ("No speaker there looks like it, so the one that replaced it "
                "has to be calibrated.")
    return {"can_play": False,
            "cannot_play_reason": f"{gone_name}, the speaker BRight was "
            f"calibrated on, is no longer in Home Assistant. {then}",
            "missing_speaker": gone,
            "replacement": match["entity_id"] if match else None}


# The last answer (`_can_play`), and what Home Assistant was last told.
_SPEAKER_SAID: dict = {}


async def _speakers() -> dict:
    """The one answer about the speakers, for the page, `bright.get_status`
    and, through the file it leaves for Home Assistant, the status sensor."""
    profiles = await _speaker_profiles()
    answer = _can_play(profiles)
    _SPEAKER_SAID["answer"] = answer
    await asyncio.to_thread(_publish_speaker, answer)
    return {"profiles": profiles, **answer}


def _publish_speaker(answer: dict) -> None:
    """Leave the answer where Home Assistant can read it, when it changed.

    A file of its own: the conductor rewrites the show state from nothing at
    every start and stop. With the integration switched off there is no
    shared folder, and nobody to tell."""
    target = SHARED_DIR / "speaker.json"
    if not SHARED_DIR.is_dir() or (
            answer == _SPEAKER_SAID.get("published") and target.is_file()):
        return
    try:
        atomic_write.write_json(target, answer, indent=2)
    except OSError as exc:
        log.warning("could not tell Home Assistant about the speaker: %s", exc)
        return
    _SPEAKER_SAID["published"] = answer


# How often the speaker is looked for while nobody has the page open.
SPEAKER_WATCH_S = 60.0


async def _watch_speakers() -> None:
    """Notice a speaker that left Home Assistant, or came back.

    Not while a show runs: it has its speaker, and reading every state of a
    big house at once can make the next cue late."""
    while True:
        try:
            if not _conductor().state.get("active"):
                await _speakers()
        except Exception as exc:  # noqa: BLE001 — looked for again in a minute
            log.warning("could not look for the speaker: %s", exc)
        await asyncio.sleep(SPEAKER_WATCH_S)


async def h_cal_profiles(request: web.Request) -> web.Response:
    return web.json_response(await _speakers())


async def h_cal_move(request: web.Request) -> web.Response:
    """Use a gone speaker's calibration on the one that replaced it.

    Only on a person's tap on Shows or Party, which names both speakers;
    nothing moves a calibration by itself. The new speaker must be in Home
    Assistant now and must not have a calibration of its own.
    """
    body = await _json_body(request)
    old = _entity(body, "from")
    new = _entity(body, "to")
    if old is None or new is None or old == new:
        return web.json_response(
            {"error": "two different media_player entities required"},
            status=400)
    states, error = await ha_client.async_states_or_error(
        "media_player", timeout=5.0)
    if error:
        return web.json_response(
            {"error": "Home Assistant did not answer, so the speaker could "
                      "not be checked: " + error}, status=503)
    if new not in {s.get("entity_id") for s in states}:
        return web.json_response(
            {"error": f"{new} is not in Home Assistant"}, status=400)
    try:
        profile = await asyncio.to_thread(calibration_store.move, old, new)
    except FileNotFoundError:
        return web.json_response(
            {"error": f"{old} has no calibration to move"}, status=404)
    except FileExistsError:
        return web.json_response(
            {"error": f"{new} already has its own calibration"}, status=409)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    log.info("calibration of %s moved to %s", old, new)
    return web.json_response({"profile": profile})


def _static_file(name: str, content_type: str):
    async def handler(request: web.Request) -> web.Response:
        return web.Response(
            text=(STATIC / name).read_text(),
            content_type=content_type,
        )
    return handler


_STARTED = time.monotonic()

# How long the end of the panel may take. Less than what run.sh waits for it
# and than the grace the Dockerfile gives the whole container.
SHUTDOWN_S = 4.5


async def _on_startup(app: web.Application) -> None:
    """Nothing is running yet, and the state file says so from the start.

    A panel that died mid-show left "playing" in it, and the integration's
    sensor went on saying so until somebody opened the panel.
    """
    _conductor()
    app["speaker_watch"] = asyncio.create_task(_watch_speakers())


async def _on_shutdown(app: web.Application) -> None:
    """An update, a restart or a stop in the middle of a show ends the show.

    What the room looked like is only in this process's memory: once it is
    gone, nothing can put the lights back, switch the laser off or silence
    the speaker.
    """
    app["speaker_watch"].cancel()
    try:
        await asyncio.wait_for(_conductor().stop(use_scene=False), SHUTDOWN_S)
    except Exception as exc:  # noqa: BLE001 — the panel is going either way
        log.warning("the show did not end cleanly: %s",
                    str(exc) or type(exc).__name__)


def build_app() -> web.Application:
    # client_max_size covers the calibration upload: ~14s of 48kHz 16-bit
    # PCM is ~1.4MB, ~1.9MB as base64 inside JSON. Default is 1MB.
    app = web.Application(middlewares=[_lan_gate], client_max_size=16 * 1024 ** 2)
    app.on_startup.append(_on_startup)
    app.on_shutdown.append(_on_shutdown)
    app.router.add_get("/api/health", h_health)
    app.router.add_get("/", h_index)
    app.router.add_get("/style.css", _static_file("style.css", "text/css"))
    app.router.add_get("/songs.js", _static_file("songs.js", "application/javascript"))
    app.router.add_get("/app.js", _static_file("app.js", "application/javascript"))
    app.router.add_get("/changelog.js", _static_file("changelog.js", "application/javascript"))
    app.router.add_get("/CHANGELOG.md", _static_file("../CHANGELOG.md", "text/markdown"))
    app.router.add_get("/favicon.svg", _static_file("favicon.svg", "image/svg+xml"))
    app.router.add_get("/api/status", h_status)
    # Lab
    app.router.add_get("/api/lifx/devices", h_lifx_devices)
    app.router.add_post("/api/lifx/discover", h_lifx_discover)
    app.router.add_post("/api/lifx/probe", h_lifx_probe)
    app.router.add_post("/api/lifx/rate-test", h_lifx_rate_test)
    app.router.add_post("/api/lifx/waveform-demo", h_lifx_waveform_demo)
    app.router.add_get("/api/ha/entities", h_ha_entities)
    app.router.add_post("/api/ha/latency-probe", h_ha_latency_probe)
    app.router.add_get("/api/job/{job_id}", h_job)
    app.router.add_get("/api/lab/report", h_lab_report)
    # Light map
    app.router.add_get("/api/map", h_map)
    app.router.add_post("/api/map/fixture", h_map_upsert)
    app.router.add_delete("/api/map/fixture/{fixture_id}", h_map_remove)
    app.router.add_post("/api/map/import-lifx", h_map_import_lifx)
    app.router.add_get("/api/map/candidates", h_map_candidates)
    app.router.add_get("/api/map/areas", h_map_areas)
    app.router.add_post("/api/map/add-lifx", h_map_add_lifx)
    # Effects — the builder, the preview, the presets
    app.router.add_get("/api/effects/catalog", h_effects_catalog)
    app.router.add_post("/api/effects/describe", h_effect_describe)
    app.router.add_post("/api/effects/invent", h_effect_invent)
    app.router.add_post("/api/effects/preview", h_effects_preview)
    app.router.add_post("/api/effects/preview-live", h_effects_live)
    app.router.add_get("/api/effects/presets", h_effect_presets)
    app.router.add_post("/api/effects/presets", h_effect_preset_save)
    app.router.add_delete("/api/effects/presets/{name}", h_effect_preset_remove)
    # Parties — saved evenings, startable by name
    app.router.add_get("/api/parties", h_parties)
    app.router.add_post("/api/parties", h_party_save)
    app.router.add_delete("/api/parties/{name}", h_party_remove)
    # Shows (the bridge forwards bright.* service calls to /api/show/*)
    app.router.add_post("/api/show/compile", h_show_compile)
    app.router.add_post("/api/director/check", h_director_check)
    app.router.add_post("/api/show/start_show", h_show_start)
    app.router.add_post("/api/show/metronome", h_show_start)
    app.router.add_post("/api/show/stop_show", h_show_stop)
    app.router.add_post("/api/show/nudge", h_show_nudge)
    app.router.add_post("/api/show/nudge/keep", h_show_nudge_keep)
    app.router.add_post("/api/party/skip", h_party_skip)
    app.router.add_post("/api/live/start", h_live_start)
    app.router.add_post("/api/live/stop", h_live_stop)
    app.router.add_get("/api/live/state", h_live_state)
    app.router.add_post("/api/live/pad", h_live_pad)
    app.router.add_post("/api/live/tap", h_live_tap)
    app.router.add_post("/api/live/rec", h_live_rec)
    app.router.add_post("/api/live/clip/{id}", h_live_clip)
    app.router.add_delete("/api/live/clip/{id}", h_live_clip)
    # The v2 name for the same door, so a panel served before this update
    # keeps working: a body of taps becomes a clip either way.
    app.router.add_post("/api/live/loop", h_live_loop)
    app.router.add_delete("/api/live/loop/{id}", h_live_clip)
    app.router.add_post("/api/live/effect", h_live_effect)
    app.router.add_post("/api/live/aux", h_live_aux)
    # The socket every gesture rides; the routes above are its fallback.
    app.router.add_get("/api/live/ws", h_live_ws)
    app.router.add_post("/api/show/autosync", h_show_autosync)
    app.router.add_post("/api/show/party_mode", h_show_party)
    # `start_party` is party_mode under the name the service uses: an
    # automation asks for a party, not for a mode.
    app.router.add_post("/api/show/start_party", h_show_party)
    app.router.add_post("/api/show/list_parties", h_party_list_for_bridge)
    app.router.add_post("/api/show/get_status", h_status_for_bridge)
    app.router.add_post("/api/show/import_show", h_import_show_for_bridge)
    app.router.add_get("/api/show/state", h_show_state)
    app.router.add_get("/api/show/{hash}/versions", h_show_versions)
    app.router.add_post("/api/show/{hash}/versions/{id}/activate",
                        h_show_version_activate)
    app.router.add_post("/api/show/{hash}/versions/{id}/rename",
                        h_show_version_rename)
    app.router.add_delete("/api/show/{hash}/versions/{id}",
                          h_show_version_delete)
    app.router.add_get("/api/show/{hash}/script", h_show_script)
    app.router.add_put("/api/show/{hash}/script", h_show_script_save)
    app.router.add_post("/api/show/{hash}/script/import", h_show_script_import)
    app.router.add_post("/api/show/{hash}/revise", h_show_revise)
    app.router.add_get("/api/show/{hash}/cues", h_show_cues)
    app.router.add_get("/api/show/{hash}/director", h_show_director)
    app.router.add_get("/api/show/{hash}/prompt", h_show_prompt)
    app.router.add_get("/api/track/{hash}/waveform", h_track_waveform)
    app.router.add_post("/api/show/{hash}/preview", h_show_preview)
    app.router.add_post("/api/show/{hash}/outline", h_show_outline)
    # Library
    app.router.add_get("/api/media/tree", h_media_tree)
    app.router.add_post("/api/media/folder", h_media_folder)
    app.router.add_get("/api/library", h_library)
    app.router.add_post("/api/library/analyze", h_library_analyze)
    app.router.add_get("/api/track/{hash}/analysis", h_track_analysis)
    # Calibration
    app.router.add_get("/api/media/source", h_media_source)
    app.router.add_post("/api/media/source/rediscover", h_media_rediscover)
    app.router.add_post("/api/calibrate/reference", h_cal_reference)
    app.router.add_post("/api/calibrate/ping", h_cal_ping)
    app.router.add_post("/api/calibrate/play", h_cal_play)
    app.router.add_post("/api/calibrate/stop", h_cal_stop)
    app.router.add_delete("/api/calibrate/profile/{entity}",
                          h_cal_profile_delete)
    app.router.add_post("/api/calibrate/analyze", h_cal_analyze)
    app.router.add_post("/api/calibrate/taps", h_cal_taps)
    app.router.add_post("/api/calibrate/manual", h_cal_manual)
    app.router.add_post("/api/calibrate/adjust", h_cal_adjust)
    app.router.add_get("/api/calibrate/profiles", h_cal_profiles)
    app.router.add_post("/api/calibrate/move", h_cal_move)
    app.router.add_post("/api/playback/check", h_playback_check)
    return app


# The option's names, which are bashio's, in Python's words.
_LOG_LEVELS = {"trace": "DEBUG", "notice": "INFO", "fatal": "CRITICAL"}


def main() -> None:
    level = _options_from_env()["log_level"].lower()
    logging.basicConfig(level=getattr(logging, _LOG_LEVELS.get(
                            level, level.upper()), logging.INFO),
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    port = panel_port.resolve()
    # Bound before the "listening" line, because the old order announced a
    # port it then failed to take — every log this add-on has ever written
    # about port 8095 says it was listening on it.
    try:
        sock = panel_port.bind(BIND_HOST, port)
    except panel_port.PortInUse as exc:
        log.error("%s", exc.strerror or exc)
        raise SystemExit(1) from None
    log.info("BRight panel v%s listening on %s:%s", ADDON_VERSION, BIND_HOST, port)
    web.run_app(build_app(), sock=sock, access_log=None, print=None,
                shutdown_timeout=1.0)


if __name__ == "__main__":
    main()
