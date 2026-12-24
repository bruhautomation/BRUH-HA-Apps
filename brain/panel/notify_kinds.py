"""Which phones hear which kind of message, how loudly, and when it waits.

The table in ⚙ › Notifications, kept in the panel's settings under
`notify_kinds`. Every part of it is an exception to what was there before it:
a kind with no phones goes to the phone chosen above it, a kind with no hours
keeps the house's own, and an empty table changes nothing.

**Safety is the kind the table can only add to.** Its phones are always the
chosen phone and then any named here, it takes no hours of its own, and it can
be made louder and never silent, so no setting here keeps a leak from anybody
who would have heard of it.

Pure, and read by both halves: `published` is what Home Assistant's own
`brain.notify` action sends by (`custom_components/brain/notify_kinds.py`),
so an automation and brAIn cannot disagree about who hears what.
"""
from __future__ import annotations

import re
from typing import NamedTuple

KINDS = ("safety", "chores", "kids", "info")
SETTING = "notify_kinds"
ACTION = "brain.notify"
# How a message of a kind sounds, "" being the phone's own way.
SOUNDS = {"safety": ("loud",), "chores": ("silent",), "kids": ("silent",),
          "info": ("silent",)}
# `quiet` as stored: absent keeps the house's hours, this is none at all, and
# a pair is the kind's own.
NO_HOURS = "none"
MAX_PHONES = 10
_SERVICE_RE = re.compile(r"^notify\.[a-z0-9_]{1,100}$")


class Route(NamedTuple):
    """Where a kind goes. Two kinds with equal routes are one message."""

    phones: tuple[str, ...]
    sound: str
    quiet: tuple | None         # None: the house's own hours


def bare(service) -> str:
    """A notify service without its domain: the option takes either."""
    return str(service or "").strip().removeprefix("notify.")


def acts_in(action) -> str:
    """The domain of an action as the rules about messages read it: sending
    by kind is sending a notification, not asking brAIn for something."""
    action = str(action or "").strip().lower()
    return "notify" if action == ACTION else action.partition(".")[0]


def _hours(value) -> tuple[int, int]:
    pair = list(value) if isinstance(value, (list, tuple)) else []
    if len(pair) != 2 or any(isinstance(h, bool) or not isinstance(h, int)
                             or not 0 <= h <= 23 for h in pair):
        raise ValueError("quiet hours must be two whole hours, 0-23")
    if pair[0] == pair[1]:
        raise ValueError("quiet hours must start and end at different hours")
    return pair[0], pair[1]


def _clean_row(kind: str, row) -> dict:
    if not isinstance(row, dict) or set(row) - {"phones", "sound", "quiet"}:
        raise ValueError(f"{kind} must be phones, sound and quiet hours")
    out: dict = {}
    phones = row.get("phones") or []
    if not isinstance(phones, list) or len(phones) > MAX_PHONES or not all(
            isinstance(p, str) and _SERVICE_RE.match(p) for p in phones):
        raise ValueError(f"phones must be at most {MAX_PHONES} notify services")
    if phones:
        out["phones"] = list(dict.fromkeys(phones))
    sound = row.get("sound") or ""
    if sound and sound not in SOUNDS[kind]:
        raise ValueError(f"{kind} cannot have that sound")
    if sound:
        out["sound"] = sound
    quiet = row.get("quiet")
    if quiet and kind == "safety":
        raise ValueError("safety messages have no quiet hours of their own")
    if quiet:
        out["quiet"] = quiet if quiet == NO_HOURS else list(_hours(quiet))
    return out


def clean(value) -> dict:
    """The table as it is stored: only the kinds that say something. Raises
    ValueError on anything that is not one."""
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - set(KINDS):
        raise ValueError(f"notify_kinds is a table of {', '.join(KINDS)}")
    rows = {kind: _clean_row(kind, value[kind] or {})
            for kind in KINDS if kind in value}
    return {kind: row for kind, row in rows.items() if row}


def read(value) -> dict:
    """`clean` for a file: a row that cannot be read is a row not set."""
    out: dict = {}
    for kind in KINDS:
        try:
            out.update(clean({kind: (value or {}).get(kind)}))
        except (ValueError, AttributeError):
            continue
    return out


def route(table: dict, kind: str, main: str) -> Route:
    """Where a message of `kind` goes. `main` is the phone chosen above the
    table, "" for none."""
    kind = kind if kind in KINDS else "info"
    row = (table or {}).get(kind) or {}
    named = row.get("phones") or []
    phones: dict[str, str] = {}
    for service in ([main, *named] if kind == "safety" else named or [main]):
        if bare(service):
            phones.setdefault(bare(service), service)
    quiet = row.get("quiet")
    return Route(tuple(phones.values()), row.get("sound") or "",
                 None if not quiet else (None, None) if quiet == NO_HOURS
                 else tuple(quiet))


def sound_data(service: str, sound: str) -> dict:
    """The companion app's own keys for a sound, both platforms at once: each
    ignores the other's. {} for a notifier that would not read them."""
    if not sound or not bare(service).startswith("mobile_app_"):
        return {}
    if sound == "loud":
        return {"ttl": 0, "priority": "high", "channel": "alarm_stream",
                "push": {"interruption-level": "critical",
                         "sound": {"name": "default", "critical": 1,
                                   "volume": 1.0}}}
    # Android fixes how a channel sounds the first time it is used, so the
    # silent one has its own.
    return {"channel": "Silent", "importance": "low",
            "push": {"sound": "none"}}


def published(table: dict, main: str, hours: tuple) -> dict:
    """The table as `brain.notify` reads it: every kind, worked out."""
    out = {}
    for kind in KINDS:
        at = route(table, kind, main)
        quiet = hours if at.quiet is None else at.quiet
        out[kind] = {
            "phones": [{"service": bare(p), "data": sound_data(p, at.sound)}
                       for p in at.phones],
            "quiet": list(quiet) if kind != "safety"
            and None not in quiet and quiet[0] != quiet[1] else None}
    return out


__all__ = ["ACTION", "KINDS", "MAX_PHONES", "NO_HOURS", "Route", "SETTING",
           "SOUNDS", "acts_in", "bare", "clean", "published", "read", "route", "sound_data"]
