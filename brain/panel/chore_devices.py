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
import time

import closed_matters
import numfmt
from checks import _trigger_words
from checks._util import join_names

NOT_A_READING = frozenset({"", "unavailable", "unknown", "none"})
# Around the moment Home Assistant came back, every state is written again.
RESTART_S = 600
# How long it has to have read without a break to count as working again.
STEADY_S = 30 * 60
# What a device's own network says of one that is not there.
GONE = frozenset({"dead", "offline", "disconnected"})
# Entities Home Assistant writes by itself, which say nothing about whether
# their device is there.
NOT_THE_DEVICE = frozenset({"update", "button", "scene"})
# A battery reading this is a new battery, not an old one between two readings.
WELL_UP_PCT = 50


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


def works(must, rows: dict, since: float, now: float, *, power=(),
          proof: float = 0.0, rewritten=lambda at: False) -> tuple[float, bool] | None:
    """Whether one quiet device works again. Both readers ask this one: a pass
    of the checks (`chore_clear._Pass._back`) and the look between two (`look`).

    ``rows`` is ``{entity: its state}`` for the device, ``must`` the entities
    of it that were reported (none for a device only its name points to, where
    no entity of it may be unavailable), ``since`` when it was last known to be quiet, ``proof``
    when its own network last heard it, ``rewritten`` whether a time is only a
    restart writing every state again.

    ``(0, False)`` for not: what was reported has no reading (what else of the
    device changed proves nothing), its network says it is gone, or a battery
    in ``power`` is no new one. None where nothing says. Else since when, and
    whether that is steady: it has read without a break for `STEADY_S`. A
    dying battery comes back for a minute, so one that is not steady yet is
    only waited on (`todo_store._mark`)."""
    def reads(row) -> bool:
        return str(row.get("state") or "").strip().lower() not in NOT_A_READING

    said = {str(r.get("state") or "").strip().lower() for e, r in rows.items()
            if e.split(".", 1)[0] not in NOT_THE_DEVICE}
    if (not all(e in rows and reads(rows[e]) for e in must) or said & GONE
            or not must and (said <= NOT_A_READING or "unavailable" in said)):
        return 0.0, False
    if power and not any(_level(rows.get(e)) >= WELL_UP_PCT for e in power):
        return 0.0, False
    # A remote's press is its event entity's own state, which a restart puts
    # back as it was; anything else is when its state last changed.
    pressed = [_at(r["state"]) for e, r in rows.items() if e.startswith("event.")]
    changed = [at for e, r in rows.items() if reads(r)
               and e.split(".", 1)[0] not in NOT_THE_DEVICE and not e.startswith("event.")
               and (at := _at(r.get("last_changed"))) and not rewritten(at)]
    heard = max([proof, *pressed, *changed])
    if heard <= since:
        return None
    # What has not changed since it came back says when that was.
    back = min([heard, *(at for at in changed if at > since)])
    return back, now - max(back, *(
        _at(rows[e].get("last_changed")) for e in must or rows)) >= STEADY_S


def _level(row) -> float:
    try:
        return float((row or {}).get("state"))
    except (TypeError, ValueError):
        return 0.0


def look(item: dict, live: dict, up_since: float = 0.0, now: float | None = None
         ) -> dict[str, tuple[float, bool]] | None:
    """`works` for each quiet thing of an item, off what the bus has heard
    since the last pass looked (`chore_clear` wrote ``quiet``, ``quiet_at``,
    ``must`` and ``power``). None: nothing newer than the pass, which stands. ``up_since`` is
    when the bus last connected: what changed around it was written again by a
    restart, and proves nothing."""
    now = time.time() if now is None else now
    out = {}
    for eid, family in (item.get("quiet") or {}).items():
        rows = {e: live[e] for e in family if e in live}
        if not rows:
            continue
        found = works(
            (item.get("must") or {}).get(eid) or (), rows, float(item.get("quiet_at") or 0), now,
            power=(item.get("power") or {}).get(eid) or (),
            rewritten=lambda at: bool(up_since) and abs(at - up_since) <= RESTART_S)
        # What the pass measures over days still stands against a moment's word.
        if found and not (found[0] and eid in (item.get("reported") or ())):
            out[eid] = found
    return out or None


# The reports that ask one job of a device: get it answering again.
ANSWERING = frozenset({
    "dev.unavailable", "dev.battery_low", "dev.frozen", "dev.zha_unseen",
    "dev.zwave_dead", "net.connectivity", "net.silent", "people.phone_silent",
    "people.tracker_stale", _trigger_words.SOURCE.removeprefix("check:")})
_UPDATE = re.compile(r"\b(?:updat\w+|firmware|upgrad\w+)\b", re.I)


def job(source, fault="", words="", gone=False) -> str:
    """What a report asks to be done with its device: "answer" (it is quiet,
    or its battery or link is the trouble), else its check, else its kind of
    fault. "" when nothing says."""
    source = str(source or "")
    if source.startswith("check:"):
        return "answer" if source.removeprefix("check:") in ANSWERING else source
    if fault:
        return "answer" if fault in ("silent", "battery") else f"fault:{fault}"
    if _UPDATE.search(words):
        return "update"
    return "answer" if gone or closed_matters.faults(words) & {"link", "battery"} else ""


class About:
    """What `todo_store` asks about its items: which devices one is about
    (called), and whether two ask for the same job (`same_job`)."""

    def __init__(self, names: dict, ledger: dict | None = None):
        self.names, self.ledger = names, ledger or {}

    def __call__(self, entry: dict) -> dict[str, str]:
        return about(entry, self.names, self.ledger)

    def _jobs(self, entry: dict) -> set[str]:
        out = set()
        for row in (entry, *(entry.get("also") or ())):
            known = self.ledger.get(row.get("finding_key")) or {}
            out.add(job(row.get("source") or known.get("source"),
                        str(known.get("fault") or ""),
                        f"{row.get('text')} {row.get('claim') or ''}",
                        row.get("gone") is True))
        return out - {""}

    def same_job(self, one: dict, other: dict) -> bool:
        """Two items about one device are one only where they ask for one job:
        a new battery and a firmware update stay two. Where nothing says what
        either asks, they have to say the same thing."""
        mine, theirs = self._jobs(one), self._jobs(other)
        if mine or theirs:
            return bool(mine & theirs)
        import findings_store  # noqa: PLC0415 — it imports this
        a, b = (findings_store._settled_words(str(e.get("text") or ""))  # noqa: SLF001
                for e in (one, other))
        return bool(a and b) and 2 * len(a & b) >= max(len(a), len(b))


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


__all__ = ["About", "about", "job", "look", "said", "works"]
