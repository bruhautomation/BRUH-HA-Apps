#!/usr/bin/env python3
"""A console command's answer, including what a plugin printed instead.

RCON hands back only what a command sends to *its sender*. Vanilla commands
do that; many plugins do not: SkinsRestorer's `skin set` and `sr status`,
Skript's `sk reload`, a data pack `reload`'s failures all write to the
server's console logger and send the RCON sender nothing. So a command typed
through RCON came back as "" whether it worked or not, and a caller could
not tell success from failure.

The server's console is already on disk (`console.log`, the launcher's
copy of stdout, which the panel's live console tails). So the lines the
server writes in the moment after the command are its answer: read from
where the file ended before the command was sent, with the panel's own RCON
chatter and the server's echo of the command left out.

Used by the HA bridge (`rcon_command`) and the panel's console box, and with
`always=True` by the world-scripts writer, which wants Skript's or the data
pack loader's errors even when RCON also said something.

The console is everybody's, though: a data pack's `say`, a player's chat, a
join in the same seconds came back as the command's answer, and a plugin
that answers later than RCON's packet (from its own thread) answers a
connection that is already closed, so its words were lost. So on Paper and
its forks a command goes first through the BRUH Sight plugin (`sight`):
it runs the command as a sender of its own and hands back only what was said
to that sender, waiting for a late answer. The console is read only where
Sight is not there to ask (vanilla, Fabric, a server still starting, an
older plugin), and then without the lines that are somebody speaking or
something happening in the world.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

# A log line's prefix: Paper's `[12:34:56 INFO]: `, vanilla's
# `[12:34:56] [Server thread/INFO]: `, Fabric's `[12:34:56] [Server thread/INFO] (Mod): `.
_PREFIX = re.compile(r"^\[[^\]]*\](?:\s*\[[^\]]*\])?(?:\s*\([^)]*\))?:?\s?")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_COLOUR = re.compile(r"§.")
# Lines that are the server talking about RCON, not answering the command:
# the connection opening and closing, and the "issued server command" echo
# (Essentials and Paper write one for every console command).
_NOISE = (
    re.compile(r"Thread RCON Client /\S+ (started|shutting down)"),
    re.compile(r"\bissued server command: ", re.IGNORECASE),
    re.compile(r"^\s*$"),
)
# Somebody speaking, or something happening in the world, in the same
# seconds is never the command's answer: a player's chat, a `say` by the
# server, a data pack's function or a command block ("[Server] …", "[@] …"),
# what Paper logs as "System chat", a join, a leave, an advancement.
_ELSEWHERE = re.compile(
    r"^(?:\[Not Secure\] |System chat: |<[^>]{1,40}> |\[(?:Server|Rcon|@)\] )"
    r"|^[A-Za-z0-9_.*\-]{1,32} (?:joined|left) the game$"
    r"|^[A-Za-z0-9_.*\-]{1,32} has (?:made the advancement|completed the challenge"
    r"|reached the goal) \[")

# A block or entity check written as `execute if block … run say ok` (#761):
# `say` broadcasts, so every check put "[Rcon] ok" in every player's chat —
# about 1,300 times in one build. The same check without its `run say`
# answers the sender alone, "Test passed" or "Test failed". A say of one
# word after a test is a check; anything longer is an announcement.
_PROBE = re.compile(r"^(?P<test>(?:minecraft:)?execute\s.*?\b(?:if|unless)\s.+?)"
                    r"\s+run\s+(?:minecraft:)?say\s+\S{1,24}\s*$", re.IGNORECASE)

WAIT_S = 1.0       # how long a silent command is listened for
# How long Sight waits for a late answer to a command that said nothing at
# once. Only a command that says nothing at all costs it, and it stays well
# inside the integration's 15 s for a command.
SIGHT_WAIT_S = 3.0
# Sight's own wait for the server thread (10 s) and the round trip.
SIGHT_SLACK_S = 12.0
SIGHT_ENDPOINT = Path("plugins") / "BruhSight" / "endpoint.json"
SETTLE_S = 0.3     # once lines arrive, this long with nothing new ends it
STEP_S = 0.1


def quiet_probe(cmd: str) -> str:
    """`cmd` without the `run say <word>` a check ends in, or `cmd`."""
    m = _PROBE.match(str(cmd or "").strip())
    if not m or re.search(r"\srun\s", m.group("test"), re.IGNORECASE):
        return cmd
    return m.group("test")


def plain(text: str) -> str:
    """Text without ANSI escapes or `§` colour codes."""
    return _COLOUR.sub("", _ANSI.sub("", str(text or "")))


def readable(raw_lines: list[str]) -> list[str]:
    """The lines a person would read as the answer: prefixes and colour off,
    RCON chatter, the command's echo and other people's words left out."""
    out: list[str] = []
    for raw in raw_lines:
        line = plain(raw).rstrip()
        text = _PREFIX.sub("", line, count=1) if line.startswith("[") else line
        if any(p.search(text) or p.search(line) for p in _NOISE) or _ELSEWHERE.search(text):
            continue
        out.append(text)
    return out


def log_end(path: Optional[Path]) -> Optional[int]:
    """Where the console file ends now, or None when there is none to read."""
    if path is None:
        return None
    try:
        return Path(path).stat().st_size
    except OSError:
        return None


def lines_since(path: Path, start: int, limit: int = 65_536) -> list[str]:
    """The whole lines written to `path` after byte `start` (a file that was
    rotated meanwhile is read from its beginning)."""
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, 2)
            if size < start:
                start = 0
            fh.seek(start)
            chunk = fh.read(min(limit, max(0, size - start)))
    except OSError:
        return []
    text = chunk.decode("utf-8", errors="replace")
    if not text.endswith("\n"):
        # A line still being written is read on the next look.
        text = text[: text.rfind("\n") + 1]
    return text.splitlines()


def listen(path: Path, start: int, *, wait: float = WAIT_S, settle: float = SETTLE_S,
           until: Optional[re.Pattern] = None,
           sleep: Callable[[float], None] = time.sleep,
           clock: Callable[[], float] = time.monotonic) -> list[str]:
    """The readable console lines written after `start`, collected until
    `wait` runs out, `settle` passes with nothing new once something came,
    or a line matches `until`."""
    deadline = clock() + wait
    got: list[str] = []
    last_change = clock()
    while True:
        lines = readable(lines_since(path, start))
        now = clock()
        if len(lines) != len(got):
            got, last_change = lines, now
            if until is not None and any(until.search(line) for line in got):
                return got
        if now >= deadline or (got and now - last_change >= settle):
            return got
        sleep(STEP_S)


class CommandFailed(RuntimeError):
    """The command was sent and did not come back with an answer."""


def sight_command(server_dir: Optional[Path], cmd: str, *, wait: float = SIGHT_WAIT_S,
                  settle: float = SETTLE_S, pending: Optional[re.Pattern] = None,
                  opener: Callable[..., Any] = urllib.request.urlopen) -> Optional[dict]:
    """The command run by BRUH Sight as a sender of its own: {"lines": what
    was said to that sender, "known": whether the command exists}. None when
    Sight is not there to ask, and then nothing was run. CommandFailed when
    it was sent and no answer came (it is never sent a second time)."""
    if server_dir is None:
        return None
    try:
        ep = json.loads((Path(server_dir) / SIGHT_ENDPOINT).read_text(encoding="utf-8"))
        port, token = int(ep["port"]), str(ep["token"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not token:
        return None
    body: dict[str, Any] = {"command": cmd, "wait_ms": int(max(0.0, wait) * 1000),
                            "settle_ms": int(max(0.05, settle) * 1000)}
    if pending is not None:
        body["pending"] = pending.pattern
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/command", data=json.dumps(body).encode(), method="POST",
        headers={"X-Bruh-Token": token, "Content-Type": "application/json"})
    try:
        with opener(req, timeout=wait + SIGHT_SLACK_S) as resp:
            got = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 500:
            try:
                why = json.loads(exc.read().decode("utf-8")).get("error")
            except (ValueError, OSError, AttributeError):
                why = None
            raise CommandFailed("The server hit an error running the command"
                                + (f": {str(why)[:200]}" if why else ".")) from exc
        return None            # not run: an older plugin, a refused question, too many at once (503)
    except urllib.error.URLError:
        return None            # no connection, so nothing was sent
    except (OSError, ValueError) as exc:
        raise CommandFailed("The server did not answer in time, so it is not known what "
                            "the command did.") from exc
    if not isinstance(got, dict) or not isinstance(got.get("lines"), list):
        raise CommandFailed("The server sent an answer that could not be read.")
    lines = [plain(str(line)).rstrip() for line in got["lines"]]
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    return {"lines": lines, "known": got.get("known") is not False}


def command(run: Callable[[str], str], cmd: str, log_path: Optional[Path], *,
            always: bool = False, wait: float = WAIT_S, settle: float = SETTLE_S,
            until: Optional[re.Pattern] = None, server_dir: Optional[Path] = None,
            sight_wait: float = SIGHT_WAIT_S,
            sleep: Callable[[float], None] = time.sleep,
            clock: Callable[[], float] = time.monotonic,
            opener: Callable[..., Any] = urllib.request.urlopen) -> str:
    """The command's answer: what BRUH Sight heard said to it (`server_dir`
    given, the plugin running), else `run(cmd)`'s reply, or — when that is
    empty, or `always` — the reply with the console lines the server wrote
    right after it.

    `run` is the RCON call (it raises when the server does not answer, and
    that is left to the caller). A server without a console file answers
    with RCON's reply alone, exactly as before. `always` (a reload's errors,
    which the loader writes to the console and not to the sender) reads the
    console and does not ask Sight.
    """
    if not always:
        got = sight_command(server_dir, cmd, wait=sight_wait, settle=settle, opener=opener)
        if got is not None:
            if not got["known"] and not got["lines"]:
                return f"Unknown command: {cmd.split()[0] if cmd.split() else cmd}"
            return "\n".join(got["lines"])
    start = log_end(log_path)
    reply = run(cmd)
    reply = "" if reply is None else str(reply)
    if start is None or (plain(reply).strip() and not always):
        return reply
    lines = listen(Path(log_path), start, wait=wait, settle=settle, until=until,
                   sleep=sleep, clock=clock)
    head = [plain(reply).strip()] if plain(reply).strip() else []
    return "\n".join(head + [line for line in lines if line.strip() not in head])
