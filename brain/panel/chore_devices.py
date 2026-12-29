"""Which devices a To Do item from a report is about, and what the event bus
says of them between two passes of the checks.

An item is about the device of its entity, of everything its report listed,
and of each device its own headline names ("Wake the Hall repeater and the
Hall remote"). Two items are one job only where one of them covers every
device of the other: the wider one stays, so nothing it does not name is
hidden under it (`todo_store.upkeep`). A headline is matched against the
house's own device names, whole and longest first, and a name of one word or
one two devices share says nothing.

Nothing here asks about a person's own item: the callers never hand one in.
"""
from __future__ import annotations

import datetime as dt
import re

import numfmt
from checks import _trigger_words
from checks._util import join_names

NOT_A_READING = frozenset({"", "unavailable", "unknown", "none"})
# Around the moment Home Assistant came back, every state is written again.
RESTART_S = 600


def _named(text: str, names: dict) -> dict[str, str]:
    """``{device: one of its entities}`` for each device ``text`` names."""
    low = " ".join(str(text or "").lower().split())
    by_name: dict[str, dict[str, str]] = {}
    for eid, row in names.items():
        name = " ".join(str((row or {}).get("device_name") or "").lower().split())
        if row.get("device") and len(name.split()) > 1 and name in low:
            by_name.setdefault(name, {}).setdefault(str(row["device"]), eid)
    out: dict[str, str] = {}
    for name in sorted(by_name, key=len, reverse=True):
        found = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", low)
        if not found:
            continue
        low = low[:found.start()] + "\0" * len(name) + low[found.end():]
        if len(by_name[name]) == 1:
            out.update(by_name[name])
    return out


def _listed(entry: dict, ledger: dict) -> list[str]:
    """The entities a report is filed on or lists. An automation's report is
    about the devices that no longer start it."""
    if entry.get("things"):
        return list(entry["things"])
    row = ledger.get(entry.get("finding_key")) or {}
    return [e for e in (entry.get("entity_id"), *(row.get("items") or ())) if e]


def about(entry: dict, names: dict, ledger: dict | None = None) -> dict[str, str]:
    """``{device: one of its entities}`` a stored item, or a report on its way
    to the list, is about. A thing on no device stands as ``entity:<id>``."""
    out: dict[str, str] = {}
    for eid in _listed(entry, ledger or {}):
        device = str((names.get(eid) or {}).get("device") or "")
        out.setdefault(device or f"entity:{eid}", eid)
    text = str(entry.get("text") or "")
    if entry.get("source") == _trigger_words.SOURCE and not entry.get("things"):
        # Filed before the item kept them: its own detail names them.
        said = _trigger_words.named(entry["source"], entry.get("detail"))
        found = {}
        for name in said:
            found.update({str(r["device"]): e for e, r in names.items()
                          if r.get("device") and str(r.get("name") or "") == name})
        out = found or out
    out.update({d: e for d, e in _named(text, names).items() if d not in out})
    if entry.get("device") and not any(not k.startswith("entity:") for k in out):
        out = {str(entry["device"]): str(entry.get("entity_id") or "")}
    return out


def _at(value) -> float:
    try:
        return dt.datetime.fromisoformat(
            str(value or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def look(item: dict, live: dict, up_since: float = 0.0) -> dict[str, float] | None:
    """``{entity: since}`` for each quiet thing of an item the bus has heard
    since the last pass looked (`chore_clear` wrote ``quiet`` and
    ``quiet_at``), 0 for one that has no reading now. None: nothing newer than
    the pass, which stands. ``up_since`` is when the bus last connected: what
    changed around it was written again by a restart, and proves nothing."""
    out: dict[str, float] = {}
    for eid, family in (item.get("quiet") or {}).items():
        rows = [(e, live[e]) for e in family if e in live]
        if rows and all(str(r.get("state") or "").strip().lower()
                        in NOT_A_READING for _e, r in rows):
            out[eid] = 0.0
            continue
        stamps = []
        for e, row in rows:
            state = str(row.get("state") or "").strip().lower()
            if state in NOT_A_READING:
                continue
            if e.startswith("event."):
                stamps.append(_at(row["state"]))     # when it was last pressed
                continue
            at = _at(row.get("last_changed"))
            if not (up_since and abs(at - up_since) <= RESTART_S):
                stamps.append(at)
        heard = max(stamps, default=0.0)
        if heard > float(item.get("quiet_at") or 0):
            out[eid] = heard
    return out or None


def _who(eids, names: dict) -> str:
    import findings_store  # noqa: PLC0415 — it imports this for `said`
    who = [findings_store._device_name(e, names) for e in eids]  # noqa: SLF001
    who = [n for n in dict.fromkeys(who) if n]
    return " and ".join(who) if len(who) < 3 else join_names(who, 3)


def said(item: dict, head: str, line: str) -> tuple[str, str]:
    """An item's headline and line with what its devices do now: the job is
    not asked for again once all of them work, and where some do, the line
    says which. ``head`` and ``line`` are its own words."""
    back = (item or {}).get("back") or {}
    if not back and not (item or {}).get("working_since"):
        return head, line
    import findings_store  # noqa: PLC0415
    names = findings_store._names_now()  # noqa: SLF001
    whole = item.get("working_since")
    who = _who(back or [item.get("entity_id")], names)
    since = numfmt.moment(whole or max(back.values()))
    if not who:
        return ((f"Working again since {since}", f"No longer needed: {head}")
                if whole else (head, line))
    many = len(back) > 1
    text = (f"{who} {'have' if many else 'has'} been working again since {since}")
    text = text[:1].upper() + text[1:]
    if whole:
        return text, "Nothing to do unless it stops again. Tick it off?"
    rest = _who([e for e in item.get("quiet") or {} if e not in back], names)
    return head, text + (f". Still quiet: {rest}." if rest else ".")


__all__ = ["about", "look", "said"]
