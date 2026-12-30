"""What To Do says about an automation whose trigger is on a device that is
not answering (`auto.trigger_unavailable`).

The job is at the device, so the device leads: which one, where it is, and
what stops working until it is back. The row's own `text` names the automation
and is its key, so it keeps its words.
"""
from __future__ import annotations

import re

from ._gone_words import _NO_ROOM
from ._util import House, _names_room, domain_of

SOURCE = "check:auto.trigger_unavailable"
# The longest list of devices a headline carries before it counts the rest.
_NAMED = 2
_SAID_RE = re.compile(r"(?:^|, | and )(.+?) has been unavailable for "
                      r"(\d+ days?|a day|an hour|\d+ hours?)", re.I)


def _the(name: str) -> str:
    from . import network  # noqa: PLC0415 — network imports this package
    return network.the_name(name)


def _things(names: list[str]) -> str:
    names = list(dict.fromkeys(names))
    if len(names) > _NAMED:
        return f"{_the(names[0])} and {len(names) - 1} more devices"
    return " and ".join(_the(n) for n in names)


def _line(names: list[str], automation: str, starts: bool | None) -> str:
    """What stops working, in one sentence. ``starts``: something else still
    starts the automation; None when nobody kept that."""
    one = len(set(names)) == 1
    who = "It is" if one else "They are"
    what = f"“{automation}”" if automation else "the automation"
    if starts:
        return (f"{who} not answering, so {'it' if one else 'they'} cannot "
                f"start {what}. What else starts it still works.")
    return f"{who} not answering, so {what} cannot run."


def _device(house: House, eid: str) -> str:
    """What to go and look at: the device, or a thing that is on none."""
    dev = house.device_of(eid)
    return " ".join((house.device_name(dev) if dev else house.label(eid)).split())


def _room(house: House, eids: list[str], names: list[str]) -> str:
    """Where to look, when they are all in one room their names leave out."""
    rooms = {" ".join(house.area_of(e).split()) for e in eids}
    room = rooms.pop() if len(rooms) == 1 else ""
    if (not room or room.casefold() in _NO_ROOM
            or any(_names_room(n, room) for n in names)):
        return ""
    return f" ({room})"


def words(house: House, eids: list[str], automation: str, starts: bool) -> dict:
    """The row's To Do words and its step, from the parts the check has."""
    names = list(dict.fromkeys(_device(house, e) for e in eids))
    one = len(names) == 1
    remote = all(domain_of(e) in ("event", "button") for e in eids)
    who = _things(names)
    look = (f"Press a button on {who} once, then check its battery."
            if remote and one else f"Check that {who} "
            f"{'has' if one else 'have'} power, or a good battery.")
    return {
        "todo_text": f"Check {_things(names)}{_room(house, eids, names)}",
        "todo_line": _line(names, automation, starts),
        "fix": (f"{look} If {'it is' if one else 'one is'} gone for good, "
                f"point the trigger at something that works."),
    }


def stored(source: str, detail: str, claim: str) -> tuple[str, str] | None:
    """`(headline, line)` for an item filed before the check wrote its own:
    the names are the ones its detail lists, the automation the one its claim
    quotes. None for one this cannot read."""
    if source != SOURCE:
        return None
    names = [m.group(1).strip() for m in _SAID_RE.finditer(
        " ".join(str(detail or "").split()))]
    said = re.search(r"'(.+)' is triggered by an entity", str(claim or ""))
    if not names:
        return None
    return (f"Check {_things(names)}", _line(
        names, said.group(1) if said else "",
        "Whatever else starts it is not affected" in str(detail)))


def named(source: str, detail: str) -> list[str]:
    """The devices such an item's own detail names (`chore_devices`)."""
    return [] if source != SOURCE else [
        m.group(1).strip() for m in _SAID_RE.finditer(
            " ".join(str(detail or "").split()))]


__all__ = ["SOURCE", "named", "stored", "words"]
