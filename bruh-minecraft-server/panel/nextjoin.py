#!/usr/bin/env python3
"""Changes for somebody who is not playing, kept until they next join.

A game mode, an item, a message or a skin asked for while the player is off
(`next_join` on `set_gamemode`, `give`, `companion_say` and `set_skin`) was a
refusal from the server and then a thing somebody had to remember. It waits
here instead, in `.bruh-world/next_join.json` beside the rest of what the
panel keeps for the world, so it is there after a restart and belongs to the
world it was asked in.

* **Only these four kinds, as fields.** A command that would run later,
  when nobody is looking, is never kept: `values` rebuilds each kind from
  its own fields and refuses the rest.
* **Once.** `due` takes an item out of the file before anybody carries it
  out, so a panel that stops halfway gives nothing twice. One the server
  refused is put back (`refused`) with the reason and tried at the next
  join, `TRIES` times in all.
* **It is not a backup's.** What waits is about people, not about the world
  as it was: scripts/world_extras.py leaves the file out, or a restore would
  hand over again what was already given.

`due` is called on the world thread every beat with who is on
(panel/server.py), and never from the join itself: the collector finds some
players already playing, with no join line to hang it on.
"""
from __future__ import annotations

import importlib.util
import json
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable


def _beside(name: str, filename: str):
    """A module beside this file (the panel loads modules by path)."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().parent / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


companion = _beside("bruh_mc_companion", "companion.py")
import skins  # noqa: E402  (scripts/, which panel/server.py puts on the path)

FILE = "next_join.json"
KEEP_S = 30 * 86400
MAX_WAITING = 50
TRIES = 3
SETTLE_S = 5            # after the join: their game has loaded and can show it
MESSAGE_MAX = 640
KINDS = ("gamemode", "give", "message", "skin")
GAMEMODES = ("survival", "creative", "adventure", "spectator")
# One of these replaces another for the same player: the last word counts.
_ONE_EACH = ("gamemode", "skin")
_PLAYER = re.compile(r"^[A-Za-z0-9_.*]{1,17}$")
# An item id, with the data that may follow it; no space, so nothing else.
_ITEM = re.compile(r"^[a-z0-9_.:\-/]{1,100}(?:[\[{]\S{1,500})?$", re.I)


class NextJoinError(ValueError):
    """What cannot be kept, in the words the person reads."""


def player_name(value: Any) -> str:
    """The one player a change waits for."""
    name = str(value or "").strip()
    if not _PLAYER.match(name) or name.lower() in companion.EVERYONE:
        raise NextJoinError("A change waits for one player, by name.")
    return name


def same_player(name: str, names: Iterable[str]) -> str | None:
    """Which of these names is this player: the same name first, then the
    same but for the case and a Bedrock player's prefix."""
    names = list(names)
    return name if name in names else next(
        (n for n in sorted(names) if companion.bare(n) == companion.bare(name)), None)


def values(kind: str, asked: dict[str, Any]) -> dict[str, Any]:
    """The fields of one kind, checked, and nothing else that was sent."""
    if kind == "gamemode":
        if asked.get("gamemode") not in GAMEMODES:
            raise NextJoinError(f"gamemode is one of {', '.join(GAMEMODES)}.")
        return {"gamemode": asked["gamemode"]}
    if kind == "give":
        item = str(asked.get("item") or "").strip()
        if not _ITEM.match(item):
            raise NextJoinError("item is an item id, like minecraft:torch.")
        try:
            amount = int(asked.get("amount") or 1)
        except (TypeError, ValueError):
            amount = 0
        if not 1 <= amount <= 64:
            raise NextJoinError("amount is 1 to 64.")
        return {"item": item, "amount": amount}
    if kind == "message":
        text = " ".join(str(asked.get("message") or "").split())[:MESSAGE_MAX]
        if not text:
            raise NextJoinError("Nothing to say.")
        return {"message": text, "chime": bool(asked.get("chime")),
                **{k: str(asked[k]) for k in ("name", "colour") if asked.get(k)}}
    if kind == "skin":
        skin = str(asked.get("skin") or "").strip()
        try:
            skins.command(skin, "Steve")
        except ValueError as exc:
            raise NextJoinError(str(exc)) from exc
        return {"skin": skin}
    raise NextJoinError("Only a game mode, an item, a message or a skin can wait for a player.")


def describe(item: dict[str, Any]) -> str:
    """One waiting change in a few words."""
    kind = item.get("kind")
    if kind == "gamemode":
        return f"{str(item['gamemode']).capitalize()} mode"
    if kind == "give":
        name = re.split(r"[\[{]", item["item"])[0].split(":")[-1].replace("_", " ")
        return f"{item['amount']} × {name}"
    if kind == "message":
        return f"Message: {item['message']}"
    if str(item.get("skin")).lower() in skins.CLEAR:
        return "Their own skin back"
    return f"Skin: {item['skin']}"


def _shown(row: dict[str, Any]) -> dict[str, Any]:
    """What a person, the snapshot and a service's answer see of one."""
    return {**{k: row.get(k) for k in ("id", "player", "kind", "by", "created_at",
                                       "expires_at", "note")}, "what": describe(row)}


class NextJoin:
    """What waits, one file, read once and written on every change."""

    def __init__(self, data_dir: Path, clock: Callable[[], float] = time.time):
        self.path = Path(data_dir) / FILE
        self.clock = clock
        self._lock = threading.Lock()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        rows = data.get("waiting") if isinstance(data, dict) else None
        self._rows = [r for r in rows or [] if isinstance(r, dict) and r.get("id")
                      and r.get("player") and r.get("kind") in KINDS]

    def _keep(self, rows: list[dict[str, Any]]) -> None:
        companion._atomic_write_json(self.path, {"waiting": rows})
        self._rows = rows

    def list(self) -> list[dict[str, Any]]:
        """What waits, oldest first, each with `what` it is in words."""
        with self._lock:
            return [_shown(r) for r in self._rows]

    def add(self, player: Any, kind: Any, asked: dict[str, Any], by: Any = "") -> dict[str, Any]:
        player = player_name(player)
        kind = str(kind or "")
        now = int(self.clock())
        item = {**values(kind, asked), "kind": kind, "player": player,
                "id": time.strftime("%Y%m%d", time.localtime(now)) + "-" + secrets.token_hex(3),
                "by": " ".join(str(by or "").split())[:40], "created_at": now,
                "expires_at": now + KEEP_S, "tried_at": 0, "tries": 0, "note": ""}
        with self._lock:
            who = companion.bare(player)
            rows = [r for r in self._rows if not (
                kind in _ONE_EACH and r["kind"] == kind and companion.bare(r["player"]) == who)]
            if len(rows) >= MAX_WAITING:
                raise NextJoinError(f"{MAX_WAITING} changes are already waiting. Cancel one on "
                                    "the Players tab first.")
            self._keep([*rows, item])
        return _shown(item)

    def cancel(self, item_id: str) -> dict[str, Any] | None:
        with self._lock:
            gone = next((r for r in self._rows if r["id"] == item_id), None)
            if gone is not None:
                self._keep([r for r in self._rows if r is not gone])
        return gone

    def due(self, sessions: dict[str, float]) -> list[tuple[str, dict[str, Any]]]:
        """What is to be carried out now: (the name they play under, the
        change), each already out of the file."""
        now = self.clock()
        out = []
        with self._lock:
            for r in self._rows:
                name = same_player(r["player"], sessions)
                if name and now - sessions[name] >= SETTLE_S \
                        and sessions[name] > r.get("tried_at", 0):
                    out.append((name, r))
            if out:
                taken = [r for _, r in out]
                self._keep([r for r in self._rows if r not in taken])
        return out

    def expired(self) -> list[dict[str, Any]]:
        """What waited too long, let go."""
        now = self.clock()
        with self._lock:
            old = [r for r in self._rows if now > r.get("expires_at", now)]
            if old:
                self._keep([r for r in self._rows if r not in old])
        return old

    def refused(self, item: dict[str, Any], why: str) -> bool:
        """The server did not take it: kept with the reason for the next
        join, or (False) let go once it has been tried enough."""
        item = {**item, "note": why[:200], "tries": int(item.get("tries") or 0) + 1,
                "tried_at": int(self.clock())}
        if item["tries"] >= TRIES:
            return False
        with self._lock:
            self._keep([*self._rows, item])
        return True


__all__ = ["NextJoin", "NextJoinError", "describe", "player_name", "same_player", "values", "KINDS", "FILE", "KEEP_S"]
