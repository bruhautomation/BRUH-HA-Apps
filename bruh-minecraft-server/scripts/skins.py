#!/usr/bin/env python3
"""A player's skin through SkinsRestorer, and whether it went on (#760, #762).

SkinsRestorer answers `skin set` only after it has fetched the skin — from
Mojang for a Java player's name, from MineSkin for a picture — seconds after
RCON came back with nothing, and a picture first says "Uploading skin,
please wait…". One second of listening (console_reply's) heard none of it,
so nobody could tell whether a skin had gone on.

So a skin command is listened for until SkinsRestorer's own last word — a
change, a clear, or an error — up to SKIN_WAIT_S; and SkinsRestorer's record
of the player on disk changing is a yes too (its answer to a console
command can go to the RCON sender, which is gone by then, and never reach
the console). Used by the HA bridge's `skin` kind (`set_skin`) and by a
`skin set`/`skin clear` sent through `rcon_command`.

What SkinsRestorer stored is the stronger yes, so it is read and said
(`wearing`): the record's skin, not only that the file moved. A server
without SkinsRestorer is told so before anything is sent, and any other
SkinsRestorer command (`sr …`, `skin url …`) is listened for the same way
(`console`), so its late answer comes back instead of an empty reply (1591),
through BRUH Sight when it is there, so it is SkinsRestorer's answer and not
whatever else the console printed in those seconds.
"""
from __future__ import annotations

import json
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import console_reply  # noqa: E402

SKIN_WAIT_S = 30.0
# What a skin may be: a Java Edition player's name (their skin is used), an
# https link to a picture or a texture, or clear. One token each, so nothing
# else can ride to the console.
_NAME = re.compile(r"^[A-Za-z0-9_]{3,16}$")
_URL = re.compile(r"^https://[A-Za-z0-9.\-]+(?::\d{1,5})?/[A-Za-z0-9._~%/+\-=&?#:@!$,;]{1,300}$")
_PLAYER = re.compile(r"^[A-Za-z0-9_.]{1,17}$")
CLEAR = ("clear", "reset", "default", "none", "own")
# A `skin set`/`skin clear` typed through rcon_command.
COMMAND = re.compile(r"^(?:skinsrestorer:)?skin\s+(?:set\s+\S+|clear)\s+(?P<player>[A-Za-z0-9_.]{1,17})\s*$",
                     re.IGNORECASE)
_PENDING = re.compile(r"please wait|uploading|generating|fetching|downloading", re.IGNORECASE)
_FAILED = re.compile(
    r"error|invalid|could ?n[o']t|unable|failed|not found|no such|does ?n[o']t exist|"
    r"too many|rate.?limit|cooldown|unknown|usage:|<--\[here\]", re.IGNORECASE)
_DONE = re.compile(r"\b(changed|cleared|updated|applied|set|created|saved)\b", re.IGNORECASE)
# Any SkinsRestorer command typed through rcon_command: its answer is late too.
SR_COMMAND = re.compile(r"^(?:skinsrestorer:)?(?:skin|skins|sr|skinsrestorer)(?:\s|$)", re.IGNORECASE)
NOT_INSTALLED = ("SkinsRestorer is not installed on this server, so a skin cannot be changed. "
                 "Install it from the panel's Add-ons tab (Plugins; it needs a Paper or "
                 "Purpur server) and try again.")
_UUID = re.compile(r"^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$", re.I)


def command(skin: Any, player: Any) -> str:
    """SkinsRestorer's console command for one player's skin; ValueError
    with the reason for anything else."""
    skin, player = str(skin or "").strip(), str(player or "").strip()
    if not _PLAYER.match(player):
        raise ValueError("player is one Minecraft name.")
    if skin.lower() in CLEAR:
        return f"skin clear {player}"
    if _NAME.match(skin) or _URL.match(skin):
        return f"skin set {skin} {player}"
    raise ValueError("skin is a Java Edition player's name, an https link to a skin picture "
                     "(a PNG), or clear.")


def verdict(lines: list[str], player: str) -> tuple[Optional[bool], str]:
    """(worked, the line that says so) from SkinsRestorer's console lines;
    (None, "") while it has not said yet."""
    for line in lines:
        low = line.lower()
        if not ("skin" in low or player.lower() in low):
            continue          # another plugin, in the same seconds
        if _FAILED.search(line):
            return False, line
        if _PENDING.search(line):
            continue
        if "skin" in low and _DONE.search(line):
            return True, line
    return None, ""


def installed(server_dir: Optional[Path]) -> Optional[bool]:
    """Whether SkinsRestorer is among the server's plugins: a jar named for it
    or one whose plugin.yml names it. None when there is no server folder to
    look in (nothing can be said either way)."""
    if server_dir is None:
        return None
    folder = Path(server_dir) / "plugins"
    try:
        jars = sorted(folder.glob("*.jar"))
    except OSError:
        return False
    for jar in jars:
        if "skinsrestorer" in jar.name.lower():
            return True
    for jar in jars:
        try:
            with zipfile.ZipFile(jar) as zf:
                for name in ("plugin.yml", "paper-plugin.yml"):
                    if name in zf.namelist():
                        head = zf.read(name)[:4096].decode("utf-8", "replace")
                        if re.search(r"(?im)^name:\s*['\"]?SkinsRestorer\b", head):
                            return True
        except (OSError, zipfile.BadZipFile, KeyError):
            continue
    return False


def _paths(server_dir: Path, player: str) -> list[Path]:
    """Where SkinsRestorer may keep a player's record: `players/<uuid>.player`
    (15.x, the uuid from usercache.json) and `Players/<name>.player` (14.x)."""
    root = Path(server_dir) / "plugins" / "SkinsRestorer"
    paths = [root / "Players" / f"{player.lower()}.player"]
    try:
        cache = json.loads((Path(server_dir) / "usercache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = []
    for row in cache if isinstance(cache, list) else []:
        if isinstance(row, dict) and str(row.get("name", "")).lower() == player.lower():
            paths.append(root / "players" / f"{row.get('uuid')}.player")
    return paths


def record(server_dir: Optional[Path], player: str) -> tuple:
    """SkinsRestorer's record of a player as (mtime, size, content) per place
    it may be (`_paths`), None where there is none."""
    if server_dir is None:
        return ()
    out = []
    for p in _paths(Path(server_dir), player):
        try:
            st = p.stat()
            out.append((st.st_mtime_ns, st.st_size, p.read_bytes()[:4096]))
        except OSError:
            out.append(None)
    return tuple(out)


def _identifier(raw: bytes) -> str:
    """The skin a record names: 15.x's JSON `skinIdentifier` (a link, a
    custom skin's name or a Java account's uuid), 14.x's plain skin name."""
    text = raw.decode("utf-8", "replace").strip()
    try:
        data = json.loads(text)
    except ValueError:
        return text.splitlines()[0][:200] if text else ""

    def find(node: Any) -> str:
        if isinstance(node, dict):
            for key, value in node.items():
                if "identifier" in str(key).lower() and isinstance(value, str):
                    return value
            for value in node.values():
                got = find(value)
                if got:
                    return got
        return ""
    return find(data)[:300] if isinstance(data, (dict, list)) else str(data)[:200]


def wearing(rec: tuple, player: str, asked: str = "") -> str:
    """What a record says, in words, for the answer to a skin change."""
    held = [r for r in rec if r]
    if not held:
        return f"SkinsRestorer no longer holds a skin for {player}: their own is back."
    ident = _identifier(held[-1][2])
    if not ident:
        return f"SkinsRestorer saved {player}'s new skin."
    if asked and ident.lower() == asked.lower():
        return f"SkinsRestorer saved {asked} as {player}'s skin."
    if ident.lower().startswith("http"):
        return f"SkinsRestorer saved the skin from {ident} as {player}'s skin."
    if _UUID.match(ident):
        return (f"SkinsRestorer saved {player}'s new skin"
                + (f" ({asked}'s)." if asked and _NAME.match(asked) else "."))
    return f"SkinsRestorer saved {ident} as {player}'s skin."


def apply(run: Callable[[str], str], skin: Any, player: Any, log_path: Optional[Path],
          server_dir: Optional[Path], *, cmd: Optional[str] = None, wait: float = SKIN_WAIT_S,
          sleep: Callable[[float], None] = time.sleep,
          clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """Send the skin command and wait for its answer: {"worked": True,
    False or None (nothing said in time), "reply": SkinsRestorer's words}."""
    cmd = cmd or command(skin, player)
    player = str(player).strip()
    m = re.match(r"^(?:skinsrestorer:)?skin\s+set\s+(\S+)\s", cmd, re.IGNORECASE)
    asked = m.group(1) if m else ""
    start = console_reply.log_end(log_path)
    before = record(server_dir, player)
    reply = console_reply.plain(run(cmd) or "").strip()
    if reply:
        if _FAILED.search(reply):
            return {"worked": False, "reply": reply}
        worked, line = verdict([reply], player)
        if worked is not None:
            return {"worked": worked, "reply": line}
    deadline = clock() + wait
    lines: list[str] = []
    while True:
        if before:
            now = record(server_dir, player)
            if now != before:
                return {"worked": True, "reply": wearing(now, player, asked), "stored": True}
        if start is not None:
            lines = console_reply.readable(console_reply.lines_since(Path(log_path), start))
            worked, line = verdict(lines, player)
            if worked is not None:
                return {"worked": worked, "reply": line}
        if clock() >= deadline:
            heard = " ".join(ln for ln in lines if "skin" in ln.lower())[:300]
            return {"worked": None, "reply": heard or reply}
        sleep(console_reply.STEP_S)


def unsure(server_dir: Optional[Path], player: str, wait: float) -> str:
    """Why a skin change could not be confirmed, in plain words."""
    said = f"SkinsRestorer said nothing about {player}'s skin within {wait:.0f} seconds"
    if server_dir is None:
        return said + ", so it is not known whether the skin went on."
    paths = _paths(Path(server_dir), player)
    if len(paths) < 2 and not paths[0].exists():
        return (said + f", and {player} has never joined this server, so there is no record "
                "of theirs to read. A skin is set for a player who has joined.")
    if not any(p.parent.is_dir() for p in paths):
        return (said + " and keeps its records somewhere this add-on cannot read (a database), "
                "so it is not known whether the skin went on. Ask the player to look.")
    return (said + " and its record of them did not change, so it is not known whether the "
            "skin went on (a picture link can take SkinsRestorer longer). Ask the player to look.")


def console(run: Callable[[str], str], cmd: str, log_path: Optional[Path], *,
            wait: float = SKIN_WAIT_S, settle: float = 1.0,
            server_dir: Optional[Path] = None,
            sleep: Callable[[float], None] = time.sleep,
            clock: Callable[[], float] = time.monotonic,
            opener: Optional[Callable[..., Any]] = None) -> tuple[str, bool]:
    """Any other SkinsRestorer command's answer, listened for until a line
    that is not "please wait" has stood `settle` seconds, or `wait` runs
    out. (reply, heard): heard False means nothing came in time.

    Through BRUH Sight (Paper with the plugin running) the answer is what
    SkinsRestorer said to the command's own sender, however late; without
    it, RCON's reply when it has one, otherwise the console lines written
    after it, other people's words left out."""
    extra = {"opener": opener} if opener is not None else {}
    got = console_reply.sight_command(server_dir, cmd, wait=wait, settle=settle,
                                      pending=_PENDING, **extra)
    if got is not None:
        return "\n".join(got["lines"]), bool(got["lines"])
    start = console_reply.log_end(log_path)
    reply = console_reply.plain(run(cmd) or "").strip()
    if reply or start is None:
        return reply, bool(reply)
    deadline = clock() + wait
    got_lines: list[str] = []
    changed = clock()
    while True:
        lines = console_reply.readable(console_reply.lines_since(Path(log_path), start))
        now = clock()
        if lines != got_lines:
            got_lines, changed = lines, now
        final = got_lines and not _PENDING.search(got_lines[-1])
        if (final and now - changed >= settle) or now >= deadline:
            return "\n".join(got_lines), bool(got_lines)
        sleep(console_reply.STEP_S)


__all__ = ["SKIN_WAIT_S", "COMMAND", "SR_COMMAND", "NOT_INSTALLED", "command", "verdict",
           "installed", "record", "wearing", "unsure", "apply", "console"]
