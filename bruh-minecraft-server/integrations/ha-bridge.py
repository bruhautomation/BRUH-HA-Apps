#!/usr/bin/env python3
"""Watches /config/.bruh_minecraft/requests/ for JSON request files written by
the companion HA integration, dispatches them, and writes a response file back
to /config/.bruh_minecraft/responses/<id>.json.

Also mirrors /data/panel/{stats,state,players}.json into /config/.bruh_minecraft/
every few seconds so HA Core can read them.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import shutil
import signal
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = os.environ.get(
    "BRUH_MC_SCRIPTS_DIR",
    "/opt/bruh-mc/scripts",
)
for _candidate in (_SCRIPTS_DIR, str(Path(__file__).resolve().parent.parent / "scripts")):
    if _candidate and _candidate not in sys.path:
        sys.path.insert(0, _candidate)
from rcon_client import Rcon, save_and_stop  # noqa: E402
import console_reply  # noqa: E402
import skins  # noqa: E402

PANEL_STATE = Path(os.environ.get("MC_PANEL_STATE", "/data/panel"))
SHARED = Path("/config/.bruh_minecraft")
REQ_DIR = SHARED / "requests"
RES_DIR = SHARED / "responses"
SCRIPTS_DIR = Path("/opt/bruh-mc/scripts")

# The add-on browser lives in the panel, and the bridge asks it over
# loopback — which the panel's LAN gate lets through — rather than holding a
# second copy of Modrinth search, the hash check and the per-world record.
PANEL_URL = os.environ.get("BRUH_MC_PANEL_URL", "http://127.0.0.1:8099")

RCON_HOST = "127.0.0.1"
RCON_PORT = 25575

# The server's console (the launcher's copy of stdout): where a plugin's
# answer to a console command goes when it sends RCON nothing.
CONSOLE_LOG = Path(os.environ.get("MC_CONSOLE_LOG", str(PANEL_STATE / "console.log")))

# The server's folder: SkinsRestorer's record of a player is under it.
SERVER_DIR = Path(os.environ.get("MC_SERVER_DIR", "/config/minecraft"))

MIRROR_FILES = ("stats.json", "state.json", "players.json", "world.json")
MIRROR_INTERVAL = 5
POLL_INTERVAL = 0.5
# Nobody waits this long: a request left behind while the app or Home Assistant
# was off is dropped, never run days later, and so is an answer not collected.
REQUEST_MAX_AGE = 300
RESPONSE_MAX_AGE = 600


def _log(msg: str) -> None:
    print(f"[ha-bridge {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _rcon_password() -> str:
    secret = PANEL_STATE / "rcon.secret"
    if secret.is_file():
        return secret.read_text().strip()
    return os.environ.get("RCON_PASSWORD", "")


def _write_response(req_id: str, payload: dict[str, Any]) -> None:
    RES_DIR.mkdir(parents=True, exist_ok=True)
    tmp = RES_DIR / f"{req_id}.json.tmp"
    dst = RES_DIR / f"{req_id}.json"
    tmp.write_text(json.dumps(payload))
    tmp.replace(dst)


def _chat_off() -> dict[str, Any] | None:
    """announce_ha_events off keeps the sensors and services but not chat."""
    if os.environ.get("ANNOUNCE_HA_EVENTS", "true") == "true":
        return None
    return {"ok": False, "error": "In-game messages from Home Assistant are off: "
            "switch on 'Let automations chat in-game' (announce_ha_events) "
            "in the BRUH Minecraft add-on's configuration."}


async def _rcon(command: str) -> str:
    pw = _rcon_password()

    def _exec() -> str:
        with Rcon(RCON_HOST, pw, port=RCON_PORT, timeout=5) as r:
            return r.command(command)

    return await asyncio.to_thread(_exec)


async def _rcon_answer(command: str) -> str:
    """What was said to the command (through BRUH Sight, late answers
    included); without Sight, RCON's reply, or the console lines the server
    wrote right after the command when RCON said nothing (SkinsRestorer,
    Skript and many other plugins answer the console, not the sender):
    scripts/console_reply.py."""
    pw = _rcon_password()

    def _exec(cmd: str) -> str:
        # A save answers when every loaded chunk is on disk.
        wait = 40 if cmd.startswith("save-all") else 5
        with Rcon(RCON_HOST, pw, port=RCON_PORT, timeout=wait) as r:
            return r.command(cmd)

    return await asyncio.to_thread(console_reply.command, _exec, command, CONSOLE_LOG,
                                   server_dir=SERVER_DIR)


# One skin is waited for at a time: SkinsRestorer's console lines do not
# always name the player, so two waits side by side could take each other's
# answer. They wait beside the request loop, never in it (1591): a skin's
# 30 s used to hold every other request, so the next skin, or a plain
# status, outlived the integration's own wait and came back as no answer.
_SKIN_LOCK = asyncio.Lock()
# How long one skin request may take in all, queueing included: inside the
# integration's 45 s (SKIN_TIMEOUT), so the answer always gets back.
SKIN_BUDGET_S = 40.0


async def skin(skin_value: Any, player: Any, cmd: str | None = None,
               received: float | None = None) -> dict[str, Any]:
    """Put a skin on one player and say whether it went on: from what
    SkinsRestorer stored for them, or its own words (scripts/skins.py: its
    answer comes seconds after RCON returns)."""
    pw = _rcon_password()

    def _exec(c: str) -> str:
        with Rcon(RCON_HOST, pw, port=RCON_PORT, timeout=5) as r:
            return r.command(c)

    if skins.installed(SERVER_DIR) is False:
        return {"ok": False, "error": skins.NOT_INSTALLED}
    try:
        cmd = cmd or skins.command(skin_value, player)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    received = time.monotonic() if received is None else received
    async with _SKIN_LOCK:
        wait = min(skins.SKIN_WAIT_S, SKIN_BUDGET_S - (time.monotonic() - received))
        if wait < 3:
            return {"ok": False, "error": "Another skin change was still being waited for. "
                                          "Try this one again in a moment."}
        out = await asyncio.to_thread(skins.apply, _exec, skin_value, player, CONSOLE_LOG,
                                      SERVER_DIR, cmd=cmd, wait=wait)
    if out["worked"] is False:
        return {"ok": False, "worked": False, "reply": out["reply"],
                "error": f"SkinsRestorer did not change the skin: {out['reply']}"}
    answer = {"ok": True, "worked": out["worked"], "reply": out["reply"],
              "player": str(player)}
    if out.get("stored"):
        answer["stored"] = True
    if out["worked"] is None:
        answer["note"] = skins.unsure(SERVER_DIR, str(player).strip(), wait)
    return answer


async def skinsrestorer(command: str, received: float | None = None) -> dict[str, Any]:
    """Any other SkinsRestorer command through rcon_command, with its late
    answer waited for (scripts/skins.py `console`), the time spent queued
    behind another skin counted against the same budget as a skin's."""
    if skins.installed(SERVER_DIR) is False:
        return {"ok": False, "error": skins.NOT_INSTALLED}
    pw = _rcon_password()

    def _exec(c: str) -> str:
        with Rcon(RCON_HOST, pw, port=RCON_PORT, timeout=5) as r:
            return r.command(c)

    received = time.monotonic() if received is None else received
    async with _SKIN_LOCK:
        wait = min(skins.SKIN_WAIT_S, SKIN_BUDGET_S - 5 - (time.monotonic() - received))
        if wait < 3:
            return {"ok": False, "error": "Another skin command was still being waited for. "
                                          "Try this one again in a moment."}
        reply, heard = await asyncio.to_thread(skins.console, _exec, command, CONSOLE_LOG,
                                               wait=wait, server_dir=SERVER_DIR)
    answer: dict[str, Any] = {"ok": True, "reply": reply}
    if not heard:
        answer["note"] = (f"SkinsRestorer said nothing within {wait:.0f} seconds, "
                          "so it is not known what the command did.")
    return answer


# Every request runs beside the loop, so none holds up another: a status sent
# behind thirty commands answers at once. Those that change the same thing, or
# say one thing after another, still take turns in the order they came, and
# only so many console commands are sent to the server at a time (BRUH Sight
# takes a few more than this and refuses the rest).
COMMANDS_AT_ONCE = 4
_COMMANDS = asyncio.Semaphore(COMMANDS_AT_ONCE)
_LIFE, _HANDS, _ADDONS, _SCRIPTS, _BUILDS, _PLACES, _LABELS, _WORDS = (
    asyncio.Lock() for _ in range(8))
_TURNS = {"backup": _LIFE, "restart": _LIFE, "stop": _LIFE, "rename_world": _LIFE,
          "companion_build": _HANDS, "companion_edit": _HANDS, "companion_undo": _HANDS,
          "addon_install": _ADDONS, "addon_remove": _ADDONS,
          "script_write": _SCRIPTS, "script_remove": _SCRIPTS,
          "build_save": _BUILDS, "build_delete": _BUILDS,
          "companion_zone": _PLACES, "atlas_label": _LABELS,
          "companion_identity": _WORDS, "companion_appear": _WORDS, "companion_ask": _WORDS,
          "companion_say": _WORDS, "companion_progress": _WORDS, "companion_bar": _WORDS,
          "companion_thought": _WORDS,
          "command": _COMMANDS, "say": _COMMANDS, "player_action": _COMMANDS}


def turn(request: dict[str, Any]) -> contextlib.AbstractAsyncContextManager:
    """What a request waits for before it runs. A save, and a skin (which has
    a queue of its own), can take half a minute: neither uses up one of the
    few places the quick commands have."""
    payload = request.get("payload") or {}
    command = str(payload.get("command", "") if isinstance(payload, dict) else "")
    command = command.strip().lstrip("/")
    if command.startswith("save-all") or skins.SR_COMMAND.match(command):
        return contextlib.nullcontext()
    return _TURNS.get(request.get("kind")) or contextlib.nullcontext()


_LIST_RE = re.compile(
    r"There are (?P<online>\d+) of a max(?: of)? (?P<max>\d+) players online:? ?(?P<players>.*)"
)


def parse_list(reply: str) -> dict[str, Any] | None:
    """`minecraft:list`'s answer as numbers and names, or None if unreadable.

    The same pattern the stats collector reads; `§` colour codes are
    stripped first, because a plugin that colours names would otherwise
    hand a caller `§aSteve` as a player it can never target.
    """
    plain = re.sub(r"§.", "", reply or "")
    m = _LIST_RE.search(plain)
    if not m:
        return None
    return {
        "online": int(m.group("online")),
        "max": int(m.group("max")),
        "players": [p.strip() for p in m.group("players").split(",") if p.strip()],
    }


def _read_json(name: str) -> dict[str, Any]:
    try:
        data = json.loads((PANEL_STATE / name).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


async def status() -> dict[str, Any]:
    """Who is on, asked of the server now, beside the last collected stats.

    A server that is not answering is still an answer — `reachable: false`
    with the last state the collector wrote — because "the server is down"
    is exactly what somebody asking is trying to find out, and an error
    would hide it.
    """
    out: dict[str, Any] = {"ok": True, "state": _read_json("state.json"),
                           "stats": _read_json("stats.json")}
    try:
        parsed = parse_list(await _rcon("minecraft:list"))
    except Exception as exc:  # noqa: BLE001 — offline is a state, not a failure
        parsed = None
        out["note"] = str(exc)
    out["reachable"] = parsed is not None
    out.update(parsed or {"online": 0, "max": 0, "players": []})
    return out


def _panel(method: str, path: str, body: dict | None = None, timeout: float = 150) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        PANEL_URL + path, data=data, method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            answer = json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        try:
            answer = json.loads(exc.read().decode() or "{}")
        except ValueError:
            answer = {}
        return {"ok": False, "error": answer.get("error") or f"The panel answered HTTP {exc.code}."}
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"The panel did not answer: {exc}"}
    if isinstance(answer, dict) and answer.get("error"):
        return {"ok": False, "error": answer["error"]}
    return {"ok": True, **(answer if isinstance(answer, dict) else {"result": answer})}


async def addons(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    if kind == "addon_list":
        return await asyncio.to_thread(_panel, "GET", "/api/addons")
    if kind == "addon_search":
        query = urllib.parse.urlencode({
            "kind": str(payload.get("kind") or ""), "q": str(payload.get("query") or ""),
            "offset": str(int(payload.get("offset") or 0))})
        return await asyncio.to_thread(_panel, "GET", f"/api/addons/search?{query}")
    if kind == "addon_install":
        return await asyncio.to_thread(_panel, "POST", "/api/addons/install",
                                       {"id": str(payload.get("id") or ""),
                                        "kind": str(payload.get("kind") or "")})
    pid = urllib.parse.quote(str(payload.get("id") or ""), safe="")
    return await asyncio.to_thread(_panel, "DELETE", f"/api/addons/{pid}")


async def scripts(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Skript scripts and data pack functions in the running world, written by
    the panel (panel/worldscripts.py), which checks every name and owns the
    record of what was written."""
    if kind == "script_list":
        return await asyncio.to_thread(_panel, "GET", "/api/scripts", None, 15)
    if kind == "script_write":
        return await asyncio.to_thread(_panel, "POST", "/api/scripts", {
            "kind": str(payload.get("kind") or ""), "name": str(payload.get("name") or ""),
            "content": payload.get("content"), "by": str(payload.get("by") or "")}, 60)
    path = "/api/scripts/{}/{}".format(
        urllib.parse.quote(str(payload.get("kind") or ""), safe=""),
        urllib.parse.quote(str(payload.get("name") or ""), safe=""))
    return await asyncio.to_thread(_panel, "DELETE", path, None, 60)


_JOB_ID = re.compile(r"^[0-9]{8}-[0-9a-f]{6}$")
_JOB_FIELDS = ("title", "part", "status", "progress", "bounds", "started_at",
               "finished_at", "image", "notes", "by")


async def world(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """The world's state and the build log, asked of the panel.

    The panel holds the one collector and the one writer of the build log
    (panel/mcworld.py); this only carries the request there.
    """
    if kind == "world":
        return await asyncio.to_thread(_panel, "GET", "/api/world", None, 15)
    if kind == "builds_list":
        query = urllib.parse.urlencode({k: str(payload[k]) for k in ("status", "limit")
                                        if payload.get(k)})
        return await asyncio.to_thread(_panel, "GET", "/api/builds" + (f"?{query}" if query else ""),
                                       None, 15)
    job_id = str(payload.get("id") or "")
    if job_id and not _JOB_ID.match(job_id):
        return {"ok": False, "error": f"'{job_id}' is not a build job id."}
    if kind == "build_save":
        body = {k: payload[k] for k in _JOB_FIELDS if k in payload}
        if job_id:
            return await asyncio.to_thread(_panel, "PATCH", f"/api/builds/{job_id}", body, 30)
        return await asyncio.to_thread(_panel, "POST", "/api/builds", body, 30)
    if kind == "build_delete":
        if not job_id:
            return {"ok": False, "error": "Name the job to delete (its id)."}
        return await asyncio.to_thread(_panel, "DELETE", f"/api/builds/{job_id}", None, 15)
    return {"ok": False, "error": f"unknown kind '{kind}'"}


COMPANION_KINDS = ("companion", "companion_identity", "companion_say", "companion_appear",
                   "companion_ask", "companion_build", "companion_edit", "companion_look",
                   "companion_undo", "companion_zone", "companion_progress", "companion_bar",
                   "companion_spyglass", "companion_thought", "companion_journal", "render_maps", "atlas", "atlas_room", "atlas_label",
                   "companion_legacy", "companion_legacy_retire", "rename_world")
_JOB = re.compile(r"^[A-Za-z0-9_.:\-]{1,40}$")


def _pick(payload: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: payload[k] for k in keys if k in payload}


async def companion(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """The companion's hands and the world's name, asked of the panel
    (panel/companion.py holds the one implementation; this only carries
    the request there)."""
    if kind == "companion":
        return await asyncio.to_thread(_panel, "GET", "/api/companion", None, 15)
    if kind == "companion_identity":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/identity", _pick(
            payload, ("name", "colour", "active", "by", "model")), 15)
    if kind == "companion_say":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/say", _pick(
            payload, ("to", "message", "name", "colour", "chime", "by", "next_join")), 15)
    if kind == "companion_appear":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/appear", _pick(
            payload, ("player", "seconds", "kind", "name", "colour", "chime", "text", "by")), 15)
    if kind == "companion_ask":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/ask", _pick(
            payload, ("player", "question", "options", "person", "name", "by")), 15)
    if kind == "companion_build":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/build", _pick(
            payload, ("blocks", "player", "dimension", "title", "name", "by")), 60)
    if kind == "companion_edit":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/edit", _pick(
            payload, ("blocks", "fills", "shapes", "player", "dimension", "title", "name", "by",
                      "job")), 170)
    if kind == "companion_progress":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/progress", _pick(
            payload, ("to", "text", "percent", "colour")), 15)
    if kind == "companion_bar":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/bar", _pick(
            payload, ("player", "key", "text", "percent", "end")), 15)
    if kind == "companion_spyglass":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/spyglass", _pick(
            payload, ("player", "name")), 15)
    if kind == "companion_thought":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/thought", _pick(
            payload, ("player", "text", "state", "key", "title", "percent", "name", "colour")),
            15)
    if kind == "companion_journal":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/journal", _pick(
            payload, ("player", "name")), 15)
    if kind == "render_maps":
        return await asyncio.to_thread(_panel, "POST", "/api/maps/render", _pick(
            payload, ("player", "scale", "builds", "x1", "z1", "x2", "z2", "dimension", "name")),
            290)
    if kind == "atlas":
        return await asyncio.to_thread(_panel, "POST", "/api/atlas", _pick(
            payload, ("player", "x", "y", "z", "dimension", "radius", "query")), 55)
    if kind == "atlas_room":
        return await asyncio.to_thread(_panel, "POST", "/api/atlas/room", _pick(
            payload, ("player", "room", "x", "y", "z", "dimension")), 55)
    if kind == "atlas_label":
        return await asyncio.to_thread(_panel, "POST", "/api/atlas/labels", _pick(
            payload, ("room", "building", "x", "y", "z", "dimension", "name", "by")), 55)
    if kind == "companion_look":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/look", _pick(
            payload, ("player", "x", "y", "z", "size", "dimension")), 55)
    if kind == "companion_undo" and payload.get("job"):
        job = str(payload["job"])
        if not _JOB.match(job):
            return {"ok": False, "error": f"'{job}' is not a job id."}
        return await asyncio.to_thread(_panel, "POST", f"/api/companion/jobs/{job}/undo", {}, 120)
    if kind == "companion_undo":
        action_id = str(payload.get("id") or "last")
        if action_id != "last" and not _JOB_ID.match(action_id):
            return {"ok": False, "error": f"'{action_id}' is not one of the companion's action ids."}
        return await asyncio.to_thread(_panel, "POST", f"/api/companion/actions/{action_id}/undo",
                                       {}, 60)
    if kind == "companion_zone":
        if payload.get("delete"):
            name = urllib.parse.quote(str(payload.get("name") or ""), safe="")
            return await asyncio.to_thread(_panel, "DELETE", f"/api/companion/zones/{name}",
                                           None, 15)
        return await asyncio.to_thread(_panel, "POST", "/api/companion/zones", _pick(
            payload, ("name", "x", "z", "radius", "dimension", "protect", "kind")), 15)
    if kind == "companion_legacy":
        return await asyncio.to_thread(_panel, "GET", "/api/companion/legacy", None, 15)
    if kind == "companion_legacy_retire":
        return await asyncio.to_thread(_panel, "POST", "/api/companion/legacy/retire", {}, 15)
    if kind == "rename_world":
        # Renaming the active world restarts the add-on, this bridge with it,
        # once the panel has answered.
        return await asyncio.to_thread(_panel, "POST", "/api/world/rename",
                                       {"name": str(payload.get("name") or "")}, 150)
    return {"ok": False, "error": f"unknown kind '{kind}'"}


async def handle(request: dict[str, Any], received: float | None = None) -> dict[str, Any]:
    kind = request.get("kind", "")
    payload = request.get("payload", {}) or {}
    try:
        if kind == "command":
            command = str(payload.get("command", "")).strip().lstrip("/")
            if not command:
                return {"ok": False, "error": "No command given."}
            if payload.get("announce") and (off := _chat_off()):
                return off
            sr = skins.COMMAND.match(command)
            if sr:
                # SkinsRestorer answers seconds later: wait for its word (#760).
                out = await skin(None, sr.group("player"), cmd=command, received=received)
                if out.get("error") and not out.get("reply"):
                    return {"ok": False, "error": out["error"]}
                answer = {"ok": True, "reply": out.get("reply") or out.get("error") or ""}
                if out.get("note"):
                    answer["note"] = out["note"]
                return answer
            if skins.SR_COMMAND.match(command):
                return await skinsrestorer(command.replace("\n", " "), received)
            # A check's `run say ok` would be in every player's chat (#761).
            reply = await _rcon_answer(console_reply.quiet_probe(command.replace("\n", " ")))
            if not reply.strip():
                return {"ok": True, "reply": "", "silent": True,
                        "note": "The server took the command and said nothing. A command that "
                                "matched nobody says nothing either."}
            return {"ok": True, "reply": reply}

        if kind == "skin":
            return await skin(payload.get("skin"), payload.get("player"), received=received)

        if kind == "status":
            return await status()

        if kind in ("addon_list", "addon_search", "addon_install", "addon_remove"):
            return await addons(kind, payload)

        if kind in ("script_list", "script_write", "script_remove"):
            return await scripts(kind, payload)

        if kind in ("world", "builds_list", "build_save", "build_delete"):
            return await world(kind, payload)

        if kind == "next_join":
            return await asyncio.to_thread(_panel, "POST", "/api/next-join", _pick(
                {**payload, "kind": payload.get("change")},
                ("player", "kind", "gamemode", "item", "amount", "skin", "by")), 15)

        if kind in COMPANION_KINDS:
            return await companion(kind, payload)

        if kind == "say":
            if off := _chat_off():
                return off
            msg = str(payload.get("message", "")).strip().replace("\n", " ")[:256]
            reply = await _rcon(f"say {msg}")
            return {"ok": True, "reply": reply}

        if kind == "backup":
            proc = await asyncio.create_subprocess_exec(
                str(SCRIPTS_DIR / "backup.sh"),
                # Its own kind: an automation may ask every hour, and what
                # somebody pressed Backup for is kept (panel/snapshots.py).
                env={**os.environ, "BACKUP_KIND": "asked by Home Assistant"},
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await proc.communicate()
            text = out.decode(errors="replace")[-4096:]
            if proc.returncode == 0:
                return {"ok": True, "output": text}
            # A failed backup says why: the last line the script wrote.
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            return {"ok": False, "output": text,
                    "error": "The backup did not finish: "
                             + (lines[-2] if len(lines) > 1 and lines[-1].endswith("FAILED") else
                                (lines[-1] if lines else f"backup.sh exited {proc.returncode}"))}

        if kind == "restart":
            # restart_requested makes run.sh relaunch even with crash restarts off.
            flag = PANEL_STATE / "restart_requested"
            try:
                flag.write_text("home-assistant")
                await asyncio.to_thread(save_and_stop, RCON_HOST, _rcon_password(), RCON_PORT)
            except Exception as exc:  # noqa: BLE001
                flag.unlink(missing_ok=True)
                return {"ok": False, "error": str(exc)}
            return {"ok": True}

        if kind == "stop":
            # Keeps run.sh from starting the server again, so it goes when
            # the server was not asked to stop.
            flag = PANEL_STATE / "no_restart"
            try:
                flag.write_text("1")
                await asyncio.to_thread(save_and_stop, RCON_HOST, _rcon_password(), RCON_PORT)
            except Exception as exc:  # noqa: BLE001
                flag.unlink(missing_ok=True)
                return {"ok": False, "error": str(exc)}
            return {"ok": True}

        if kind == "player_action":
            name = str(payload.get("name", ""))
            action = str(payload.get("action", ""))
            mapping = {
                "op": f"op {name}",
                "deop": f"deop {name}",
                "kick": f"kick {name}",
                "ban": f"ban {name}",
                "pardon": f"pardon {name}",
                "whitelist_add": f"whitelist add {name}",
                "whitelist_remove": f"whitelist remove {name}",
            }
            cmd = mapping.get(action)
            if not cmd:
                return {"ok": False, "error": "unknown action"}
            reply = await _rcon(cmd)
            return {"ok": True, "reply": reply}

        return {"ok": False, "error": f"unknown kind '{kind}'"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


async def _answer(path: Path, data: dict[str, Any], req_id: str, received: float) -> None:
    async with turn(data):
        # The integration takes its request back when it has waited too long.
        # Gone before it runs, so a restart in the middle never runs it twice.
        try:
            path.unlink()
        except FileNotFoundError:
            return
        except OSError as exc:
            _log(f"cannot take up {path.name}: {exc}")
            return
        try:
            result = await handle(data, received)
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc)}
    try:
        _write_response(req_id, result)
    except OSError as exc:
        _log(f"could not answer {data.get('kind')}: {exc}")


def _drop_old_answers() -> None:
    """Answers whose caller stopped waiting before they came."""
    before = time.time() - RESPONSE_MAX_AGE
    for path in RES_DIR.glob("*.json*"):
        with contextlib.suppress(OSError):
            if path.stat().st_mtime < before:
                path.unlink()


async def request_loop() -> None:
    SHARED.mkdir(parents=True, exist_ok=True)
    REQ_DIR.mkdir(parents=True, exist_ok=True)
    RES_DIR.mkdir(parents=True, exist_ok=True)
    # Requests being answered, by file, so the loop does not take one up
    # twice while it is still waiting its turn.
    waiting: dict[Path, asyncio.Task] = {}
    tidied = 0.0

    while True:
        if not tidied or time.monotonic() - tidied > RESPONSE_MAX_AGE:
            tidied = time.monotonic()
            _drop_old_answers()
        for done in [p for p, t in waiting.items() if t.done()]:
            waiting.pop(done)
        try:
            items = sorted(REQ_DIR.glob("*.json"))
        except OSError:
            items = []
        for path in items:
            if path in waiting:
                continue
            try:
                data = json.loads(path.read_text())
                if not isinstance(data, dict):
                    raise ValueError("not an object")
                stamp = data.get("ts")
                if isinstance(stamp, (int, float)) and time.time() - stamp > REQUEST_MAX_AGE:
                    raise ValueError("left behind, too old to run")
            except Exception as exc:  # noqa: BLE001
                _log(f"dropped {path.name}: {exc}")
                with contextlib.suppress(OSError):
                    path.unlink(missing_ok=True)
                continue
            req_id = str(data.get("id", path.stem))
            _log(f"request {data.get('kind')} id={req_id[:8]}")
            waiting[path] = asyncio.create_task(
                _answer(path, data, req_id, time.monotonic()))
        await asyncio.sleep(POLL_INTERVAL)


async def mirror_loop() -> None:
    SHARED.mkdir(parents=True, exist_ok=True)
    while True:
        for name in MIRROR_FILES:
            src = PANEL_STATE / name
            dst = SHARED / name
            if not src.is_file():
                continue
            try:
                if dst.is_file() and dst.stat().st_mtime >= src.stat().st_mtime:
                    continue
                shutil.copy2(src, dst)
            except Exception as exc:  # noqa: BLE001
                _log(f"mirror {name} failed: {exc}")
        await asyncio.sleep(MIRROR_INTERVAL)


def _install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    for s in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(s, lambda: sys.exit(0))


async def main() -> None:
    loop = asyncio.get_running_loop()
    _install_signal_handlers(loop)
    # Python's own pool is a handful of threads on a small machine, which a
    # few slow requests would fill.
    loop.set_default_executor(ThreadPoolExecutor(32, thread_name_prefix="bridge"))
    _log("starting request + mirror loops")
    await asyncio.gather(request_loop(), mirror_loop())


if __name__ == "__main__":
    asyncio.run(main())
