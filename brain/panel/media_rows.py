"""The Timeline's Media: what was played, where and for how long (#3004).

A television is several media players to Home Assistant (its own integration,
Google Cast, Music Assistant), and each of them logs a line whenever it drops
off, comes back or goes idle. `episodes.group` hands the media lines here
before it makes rows of them. What comes back is one stream of changes for
each real player, with only the ones that are about playing in it.

**One player is what the registry says is one.** Its entities share a device,
or their devices share a serial number, a MAC or an identifier (`same_player`).
A name is never read for it: two televisions in one room stay two. Two devices
of one integration are two things to it, so nothing ever joins those.

**Off, idle and unavailable are one state here**: nothing is playing. A move
between them is no change, and a row never begins on one.

Pure: the rows, the registry and the states come in.
"""
from __future__ import annotations

import re

import numfmt

DOMAIN = "media_player."
# What a player's states say, best first; anything else is QUIET.
RANK = ("playing", "paused", "on")
QUIET = "off"


def _read(state) -> str:
    state = str(state or "").strip().lower()
    return "playing" if state == "buffering" else state if state in RANK else QUIET


def _best(states) -> str:
    states = set(states)
    return next((s for s in RANK if s in states), QUIET)


# ---------------------------------------------------------------------------
# Which entities are one player
# ---------------------------------------------------------------------------

def _marks(device: dict) -> set[str]:
    """What identifies the thing itself, whichever integration wrote it: a
    cast id is written with and without its dashes. Short ones and fillers
    ("00000000") identify nothing."""
    raw = [device.get("serial_number")]
    for pair in (*(device.get("connections") or ()), *(device.get("identifiers") or ())):
        if isinstance(pair, (list, tuple)):
            raw += pair[1:]
    said = (re.sub(r"[^a-z0-9]", "", str(v or "").lower().removeprefix("uuid:"))
            for v in raw)
    return {m for m in said if len(m) >= 8 and len(set(m)) >= 4}


def same_player(entities, devices, names: dict) -> dict[str, dict]:
    """``{entity id: {"key", "name", "lead", "area"}}`` for the media players
    on a device: which real player each belongs to, what that is called, and
    the one entity its rows are filed on. ``names`` is ``{entity id: {"name",
    "area", "class"}}``. The zones of one receiver are places of their own and
    stay apart."""
    devs = {str(d.get("id")): d for d in devices or () if isinstance(d, dict)}
    mine: dict[str, list[dict]] = {}
    for row in entities or ():
        eid = str(row.get("entity_id") or "")
        if eid.startswith(DOMAIN) and row.get("device_id") and not row.get("disabled_by"):
            mine.setdefault(str(row["device_id"]), []).append(row)
    group = {dev: {dev} for dev in mine}
    makers = {dev: {str(r.get("platform") or "") for r in rows}
              for dev, rows in mine.items()}
    by_mark: dict[str, list[str]] = {}
    for dev in sorted(mine):
        for mark in _marks(devs.get(dev) or {}):
            by_mark.setdefault(mark, []).append(dev)
    for _mark, found in sorted(by_mark.items()):
        for other in found[1:]:
            a, b = group[found[0]], group[other]
            if a is not b and not (set().union(*(makers[d] for d in a))
                                   & set().union(*(makers[d] for d in b))):
                a |= b
                for dev in b:
                    group[dev] = a

    def called(eid: str, key: str) -> str:
        return str((names.get(eid) or {}).get(key) or "")

    out: dict[str, dict] = {}
    for members in {id(g): g for g in group.values()}.values():
        rows = [r for dev in sorted(members) for r in mine[dev]]
        zones = {str(r["entity_id"]) for r in rows
                 if called(str(r["entity_id"]), "class") == "receiver"
                 and sum(o.get("platform") == r.get("platform")
                         and o["device_id"] == r["device_id"] for o in rows) > 1}
        ids = [str(r["entity_id"]) for r in rows if str(r["entity_id"]) not in zones]
        for eid in zones:
            out[eid] = {"key": eid, "name": called(eid, "name") or eid, "lead": eid,
                        "area": called(eid, "area")}
        if not ids:
            continue
        own = [devs.get(d) or {} for d in sorted(members)]
        said = ([str(d["name_by_user"]) for d in own if d.get("name_by_user")]
                or [str(d["name"]) for d in own if d.get("name")]
                or [n for n in (called(e, "name") for e in ids) if n])
        lead = min(ids, key=lambda e: (not called(e, "area"), len(called(e, "name")), e))
        player = {"key": min(members), "lead": lead, "area": called(lead, "area"),
                  "name": min(said, key=lambda n: (len(n), n), default=lead)}
        out.update(dict.fromkeys(ids, player))
    return out


# ---------------------------------------------------------------------------
# One stream of changes for each player
# ---------------------------------------------------------------------------

def unknown_before(actions) -> list[str]:
    """The players whose first line in the window is one going quiet: what
    was playing as it opened is then that line's whole news, and is read
    rather than guessed."""
    first: dict[str, str] = {}
    for a in sorted(actions or (), key=lambda a: a.get("ts") or 0):
        eid = str(a.get("entity_id") or "")
        if eid.startswith(DOMAIN):
            first.setdefault(eid, _read(a.get("state")))
    return sorted(e for e, state in first.items() if state == QUIET)


class Media:
    """The media lines of one window, as streams, and then the words of the
    rows made from them."""

    def __init__(self, players: dict | None, devices: dict | None,
                 before: dict | None, live: dict | None, start: float | None):
        self.players, self.devices = players or {}, devices or {}
        self.before, self.live, self.start = before or {}, live, start
        self.told: dict[str, list[dict]] = {}       # lead -> its changes
        self.members: dict[str, dict[str, str]] = {}    # lead -> {entity: name}
        self.of: dict[str, dict] = {}               # lead -> its player

    def fold(self, rows: list[dict]) -> list[dict]:
        """``rows``, oldest first, with each player's lines as one stream."""
        lines: dict[str, list[dict]] = {}
        out = []
        for a in rows:
            eid = str(a["entity_id"])
            if eid.startswith(DOMAIN):
                key = (self.players.get(eid) or {}).get("key") or self.devices.get(eid)
                lines.setdefault(key or eid, []).append(a)
            else:
                out.append(a)
        for key, mine in lines.items():
            out += self._stream(key, mine)
        return sorted(out, key=lambda a: a.get("ts") or 0)

    def _stream(self, key: str, rows: list[dict]) -> list[dict]:
        heard = {str(a["entity_id"]): str(a.get("name") or a["entity_id"]) for a in rows}
        player = next((self.players[e] for e in heard if e in self.players), None) or {
            "key": key, "lead": min(heard, key=lambda e: (len(heard[e]), e)),
            "name": min(heard.values(), key=lambda n: (len(n), n)), "area": ""}
        lead = player["lead"]
        self.of[lead], self.members[lead] = player, heard
        everyone = set(heard) | {e for e, p in self.players.items() if p["key"] == key}
        reads = {e: _read(self.before[e]) for e in everyone if e in self.before}
        now, out = _best(reads.values()), []

        def tell(a: dict, state: str) -> None:
            out.append({**a, "entity_id": lead, "name": player["name"], "state": state})
        if now != QUIET and self.start is not None:
            tell({"ts": self.start, "already": True}, now)
        for a in rows:
            reads[str(a["entity_id"])] = _read(a.get("state"))
            state = _best(reads.values())
            if state != now:
                tell(a, state)
                now = state
            elif (out and (a.get("cause") or "unattributed") != "unattributed"
                  and (out[-1].get("cause") or "unattributed") == "unattributed"
                  and float(a["ts"]) - float(out[-1]["ts"]) <= 10
                  and _read(a.get("state")) == state):
                # The same press, as another of its entities logged it.
                out[-1].update(cause=a["cause"], by_name=a.get("by_name") or "")
        self.told[lead] = out
        return out

    def now(self) -> dict | None:
        """The live states, with each player's as the one its rows end in."""
        if self.live is None:
            return None
        out = dict(self.live)
        for lead, told in self.told.items():
            if not told:
                continue
            key, last = self.of[lead]["key"], told[-1]["state"]
            rows = [self.live[e] for e in set(self.members[lead]) | {
                e for e, p in self.players.items() if p["key"] == key} if e in self.live]
            state = _best(_read(r.get("state")) for r in rows)
            if state == QUIET and last == "paused":
                state = last        # it had stopped then; nothing ran on
            out[lead] = {"state": state, "last_changed": max(
                (float(r.get("last_changed") or 0) for r in rows
                 if _read(r.get("state")) == state), default=0.0)} if rows else {}
        return out

    def finish(self, episodes: list[dict], now: float | None,
               platforms: dict[str, str], integration) -> list[dict]:
        """The rows in words, without the ones in which nothing was on."""
        out = []
        for ep in episodes:
            lead = str(ep.get("entity_id") or "")
            if lead not in self.told:
                out.append(ep)
                continue
            upto = float(now) if ep.get("open") and now else ep["ended"]
            mine = [a for a in self.told[lead]
                    if ep["started"] <= float(a["ts"]) <= upto]
            if ep["last"] != (mine[-1]["state"] if mine else None):
                # The end the house gives, which no line of the logbook does.
                mine.append({"ts": ep["ended"], "state": ep["last"]})
            if all(a["state"] == QUIET for a in mine):
                continue
            self._say(ep, mine, upto)
            out.append(ep)
        self._tell_apart(out, platforms, integration)
        return out

    def _say(self, ep: dict, mine: list[dict], upto: float) -> None:
        states = {a["state"] for a in mine}
        ends = [float(a["ts"]) for a in mine[1:]] + [upto]
        played = sum(max(0.0, end - float(a["ts"])) for a, end in zip(mine, ends)
                     if a["state"] == "playing")
        did = "played" if "playing" in states else _best(states)
        if did == "played" and "on" in states and played < 0.9 * ep["duration_s"]:
            did = f"on, played for {numfmt.span(played)}"
        last = ep["last"]
        if last == "playing" and ep.get("open"):
            did, last = "playing" if did == "played" else did, QUIET
        ep["said_first"] = did
        ep["said_last"] = did if last in (QUIET, did, "playing") else last
        ep["lines"] = [{"ts": a["ts"], "cause": a.get("cause") or "unattributed",
                        "by_name": str(a.get("by_name") or ""),
                        "said": ("already " if a.get("already") else "") + (
                            "stopped" if a["state"] == QUIET else a["state"])}
                       for a in reversed(mine)]
        # On since before the window: when it began is not known here.
        if mine[0].get("already"):
            ep["already"] = True
        members = self.members[ep["entity_id"]]
        ep["entities"], ep["names"] = list(members), sorted(set(members.values()))

    def _tell_apart(self, rows: list[dict], platforms: dict[str, str],
                    integration) -> None:
        """Two players under one name, by what is different about them: their
        room, or the integration each is on. Never a number."""
        same: dict[str, dict[str, str]] = {}
        for ep in rows:
            lead = str(ep.get("entity_id") or "")
            if lead in self.told:
                same.setdefault(ep["name"].casefold(), {})[lead] = ep["name"]
        for leads in same.values():
            if len(leads) < 2:
                continue
            for said in (lambda e: self.of[e]["area"],
                         lambda e: integration(platforms.get(e, "")),
                         lambda e: ", ".join(filter(None, (
                             self.of[e]["area"], integration(platforms.get(e, "")))))):
                words = {e: said(e) for e in leads}
                if all(words.values()) and len(set(words.values())) == len(leads):
                    for ep in rows:
                        if ep.get("entity_id") in words:
                            ep["called"] = f"{ep['name']} ({words[ep['entity_id']]})"
                    break


__all__ = ["Media", "same_player", "unknown_before"]
