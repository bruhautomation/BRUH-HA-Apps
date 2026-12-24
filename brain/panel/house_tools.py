"""Does each place brAIn is used really have its Home Assistant tools?

Claude Code starts brAIn's Home Assistant server for every run, and it can
come up without it and say nothing: the server was switched off with
`/mcp` in the terminal, its config was not read, or it did not start. The
run then answers, apologises, and does nothing in the house.

`look` asks Claude Code itself, once per surface, started in that surface's
own folder with that surface's own flags, which servers it connected and
how many tools they brought (the `mcp_status` control request). Nothing is
asked of a model: no message is sent, so there is no usage, no conversation
and no transcript, which is why this may run on a timer where
`brain doctor --deep` may not.

"Could not ask" is not "has none": a CLI that is missing, too old to be
asked, or too slow leaves the last real answer standing.

The top of this file is standard library only, because the voice worker
pool loads it by path for `switched_off`.
"""
from __future__ import annotations

import asyncio
import json
import os
import time

SERVER = "home-assistant"
PROJECT = os.environ.get("BRAIN_CHAT_WORKDIR", "/config")
CLAUDE_HOME = os.environ.get("BRAIN_HOME", "/data/home")
STORE = os.environ.get("BRAIN_HOUSE_TOOLS_FILE", "/data/house-tools.json")

# What Claude Code said about one surface.
CONNECTED = "connected"
OFF = "off"                 # switched off for the folder (`/mcp` › Disable)
FAILED = "failed"           # it is set up there and did not start
MISSING = "missing"         # it is not set up there at all
UNREAD = "unread"           # nobody could ask
NONE_THERE = (OFF, FAILED, MISSING)

# Every surface that reaches the house through Claude Code, in the order
# Health lists them. `option` is the add-on option that turns it on.
SURFACES = (
    {"id": "chat", "name": "Chat and terminal", "option": None},
    {"id": "voice", "name": "Voice", "option": "enable_assist_integration"},
    # Morph's requests and the ones from Minecraft's chat are tasks too.
    {"id": "tasks", "name": "Tasks", "option": "enable_automation_integration"},
    {"id": "cards", "name": "Cards and looks", "option": None},
)
NAMES = {s["id"]: s["name"] for s in SURFACES}
# The same places inside a sentence.
SAID = {"chat": "the chat", "voice": "voice", "tasks": "tasks", "cards": "cards"}

# A look costs no usage, and it does start Claude Code once per surface.
EVERY_S = 12 * 3600
# After a look that left a surface unanswered.
RETRY_S = 3600
# One surface: a slow machine takes most of this to start Claude Code.
PROBE_S = 60
# The project's own servers are listed a moment after the start, so an
# empty list is believed only when it stays empty this long.
EMPTY_S = 8
ASK_AGAIN_S = 0.4
# One line can carry every tool's description.
LINE_LIMIT = 16 * 1024 * 1024


def state_file() -> str:
    """Where Claude Code keeps what was switched on and off, per folder."""
    folder = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        CLAUDE_HOME, ".claude")
    return os.path.join(folder, ".claude.json")


def _folder(surface: str) -> str:
    """Where a surface's runs start. The switch is kept per folder, so one
    `/mcp` › Disable in /config takes the chat, voice and tasks together."""
    return CLAUDE_HOME if surface == "cards" else PROJECT


def switched_off(surface: str = "chat") -> bool:
    """Whether the server is switched off in this surface's folder.
    Unreadable is not "off"."""
    try:
        with open(state_file(), encoding="utf-8") as handle:
            project = json.load(handle)["projects"][_folder(surface)]
        return SERVER in project["disabledMcpServers"]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def setup() -> str:
    """What decides whether a surface gets the server, as one comparable
    string: the switches, the server's own config and the folder's approval.
    A change here is a reason to look again before the timer says so."""
    try:
        with open(os.path.join(PROJECT, ".mcp.json"), encoding="utf-8") as handle:
            config = handle.read()
    except (OSError, ValueError):
        config = ""
    try:
        with open(os.path.join(PROJECT, ".claude", "settings.local.json"),
                  encoding="utf-8") as handle:
            local = json.load(handle)
        approval = [local.get(k) for k in (
            "enableAllProjectMcpServers", "enabledMcpjsonServers",
            "disabledMcpjsonServers")]
    except (OSError, ValueError, AttributeError):
        approval = []
    return json.dumps([switched_off("chat"), switched_off("cards"), config,
                       approval], sort_keys=True)


def used(options: dict) -> list[str]:
    """The surfaces this house has. None where the tools are not wanted."""
    if not options.get("enable_ha_mcp_server", True):
        return []
    return [s["id"] for s in SURFACES
            if s["option"] is None or options.get(s["option"], True)]


def _launch(surface: str) -> tuple[list[str], dict]:
    """argv and environment: the surface's own, less the prompt.

    Only what decides which servers load is repeated here, and it has to
    match: `chat_session.ChatSession._argv`, `isolation_args` in
    assist-worker-pool.py, `tool_flags` in automation-listener.sh and
    `engine.run_analyst`.
    """
    import engine  # noqa: PLC0415 — the voice pool loads this file alone
    argv = engine._claude_argv() + [
        "-p", "--verbose", "--input-format", "stream-json",
        "--output-format", "stream-json",
        # No hook of the project's runs for a question nobody asked.
        "--settings", '{"disableAllHooks":true}']
    env = engine._claude_env()
    for name in ("BRAIN_CHANNEL", "BRAIN_EXPOSED_ONLY", "BRAIN_ASSIST_ACCESS"):
        env.pop(name, None)
    house = engine.project_flags(files=False)
    if surface == "chat":
        env["BRAIN_CHANNEL"] = "chat"
    elif surface == "voice":
        argv += ["--setting-sources", ""] + house + ["--strict-mcp-config"]
        env.update(BRAIN_CHANNEL="voice", BRAIN_EXPOSED_ONLY="1",
                   BRAIN_ASSIST_ACCESS="voice")
    elif surface == "tasks":
        argv += house + ["--strict-mcp-config"]
        env["BRAIN_CHANNEL"] = "task"
    else:
        argv += ["--setting-sources", ""] + house + ["--strict-mcp-config"]
    return argv, env


class _Asked:
    """One Claude Code process that is only ever asked about itself."""

    def __init__(self, surface: str):
        self.surface = surface
        self.proc: asyncio.subprocess.Process | None = None
        self._n = 0

    async def __aenter__(self) -> "_Asked":
        argv, env = _launch(self.surface)
        folder = _folder(self.surface)
        self.proc = await asyncio.create_subprocess_exec(
            *argv, cwd=folder if os.path.isdir(folder) else None, env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=LINE_LIMIT)
        return self

    async def __aexit__(self, *_exc) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            proc.stdin.close()      # nothing was asked, so it just leaves
            await asyncio.wait_for(proc.wait(), 5)
        except (OSError, asyncio.TimeoutError):
            try:
                proc.kill()
            except ProcessLookupError:
                return
            await proc.wait()

    async def ask(self, subtype: str, **fields) -> dict:
        """One control request's answer. `EOFError` when it has gone,
        `ValueError` with its words when it refuses."""
        self._n += 1
        rid = f"tools-{self._n}"
        self.proc.stdin.write((json.dumps({
            "type": "control_request", "request_id": rid,
            "request": {"subtype": subtype, **fields}}) + "\n").encode())
        await self.proc.stdin.drain()
        while True:
            line = await self.proc.stdout.readline()
            if not line:
                raise EOFError("Claude Code stopped")
            try:
                answer = json.loads(line).get("response") or {}
            except (ValueError, AttributeError):
                continue
            if not isinstance(answer, dict) or answer.get("request_id") != rid:
                continue
            if answer.get("subtype") != "success":
                raise ValueError(str(answer.get("error") or "it refused"))
            return answer.get("response") or {}


def _row(state: str, tools: int = 0, error: str = "") -> dict:
    return {"state": state, "tools": tools, "error": str(error)[:300]}


async def _status(cli: _Asked) -> dict:
    """What it says of the server once it has made up its mind."""
    began = time.monotonic()
    while True:
        answer = await cli.ask("mcp_status")
        servers = [s for s in answer.get("mcpServers") or [] if isinstance(s, dict)]
        mine = next((s for s in servers if s.get("name") == SERVER), None)
        said = str((mine or {}).get("status") or "")
        if said == "connected":
            tools = len(mine.get("tools") or [])
            return _row(CONNECTED, tools) if tools else _row(
                FAILED, error="it started and offered no tools")
        if said == "disabled":
            return _row(OFF)
        if mine is None and time.monotonic() - began >= EMPTY_S:
            return _row(MISSING)
        if mine is not None and said != "pending":
            return _row(FAILED, error=str(mine.get("error") or said))
        await asyncio.sleep(ASK_AGAIN_S)


async def probe(surface: str) -> dict:
    """`{state, tools, error}` for one surface. Never raises."""
    async def go() -> dict:
        async with _Asked(surface) as cli:
            await cli.ask("initialize")
            return await _status(cli)
    try:
        return await asyncio.wait_for(go(), PROBE_S)
    except asyncio.TimeoutError:
        return _row(UNREAD, error=f"no answer in {PROBE_S} seconds")
    except (OSError, EOFError, ValueError) as exc:
        return _row(UNREAD, error=str(exc) or type(exc).__name__)


async def switch_on() -> str:
    """Undo `/mcp` › Disable wherever a surface runs, through Claude Code
    itself, which is the one writer of that file. "" when they are on, else
    why not. A run already going keeps what it started with."""
    async def go(surface: str) -> None:
        async with _Asked(surface) as cli:
            await cli.ask("initialize")
            await cli.ask("mcp_toggle", serverName=SERVER, enabled=True)
    for surface in ("chat", "cards"):
        if not switched_off(surface):
            continue
        try:
            await asyncio.wait_for(go(surface), PROBE_S)
        except asyncio.TimeoutError:
            return "Claude Code did not answer"
        except (OSError, EOFError, ValueError) as exc:
            return str(exc) or type(exc).__name__
        if switched_off(surface):
            return "Claude Code still has them switched off"
    return ""


async def look(surfaces: list[str], before: dict) -> dict:
    """Ask every surface in turn: the store's next contents.

    Bad news is asked for twice, so one start on a busy machine is not read
    as a surface that lost its tools; a surface nobody could ask keeps its
    last answer and the time of it.
    """
    # Read before anything is asked: what moves while this runs is looked
    # at again.
    found = {"setup": setup(), "surfaces": {}}
    for surface in surfaces:
        row = await probe(surface)
        if row["state"] in (FAILED, MISSING):
            row = await probe(surface)
        old = (before.get("surfaces") or {}).get(surface)
        if row["state"] == UNREAD and isinstance(old, dict):
            row = {**old, "unanswered": row["error"] or "no answer"}
        elif row["state"] == UNREAD:
            row = {**row, "checked_at": 0, "unanswered": row["error"] or "no answer"}
        else:
            row = {**row, "checked_at": int(time.time())}
        found["surfaces"][surface] = row
    return {"looked_at": int(time.time()), **found}


def load() -> dict:
    try:
        with open(STORE, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(store: dict) -> None:
    """Best effort: what was found is still said, only not after a restart."""
    if not os.path.isdir(os.path.dirname(STORE)):
        return              # a checkout with no /data
    import atomic_write  # noqa: PLC0415 — see the top of this file
    try:
        atomic_write.write_json(STORE, store)
    except OSError:
        pass


def due(store: dict, surfaces: list[str], now: float | None = None) -> bool:
    """Whether to look now: the timer, a setup that moved, or a surface
    this house has and nobody has asked."""
    if not surfaces:
        return False
    now = time.time() if now is None else now
    asked = store.get("surfaces") or {}
    if any(s not in asked for s in surfaces) or moved(store):
        return True
    waiting = any(asked[s].get("unanswered") for s in surfaces)
    age = now - float(store.get("looked_at") or 0)
    return not 0 <= age < (RETRY_S if waiting else EVERY_S)


def moved(store: dict) -> bool:
    return store.get("setup") != setup()


def report(store: dict, surfaces: list[str]) -> list[dict]:
    """What Health, Diagnostics and `get_health` read, one row a surface.

    The switch is read here and now, so it is never as old as the last
    look: off is off before anything was asked, and a row that said off is
    unknown again once somebody switched it on."""
    asked = store.get("surfaces") or {}
    rows = []
    for surface in surfaces:
        row = {"state": UNREAD, "tools": 0, "checked_at": 0, "error": "",
               **(asked.get(surface) or {})}
        if switched_off(surface):
            row.update(state=OFF, tools=0)
        elif row["state"] == OFF:
            row.update(state=UNREAD)
        rows.append({"id": surface, "name": NAMES[surface], **row})
    return rows


__all__ = ["CONNECTED", "EVERY_S", "FAILED", "MISSING", "NAMES", "NONE_THERE",
           "OFF", "SAID", "SERVER", "SURFACES", "UNREAD", "due", "load", "look",
           "moved", "probe", "report", "save", "setup", "state_file",
           "switch_on", "switched_off", "used"]
