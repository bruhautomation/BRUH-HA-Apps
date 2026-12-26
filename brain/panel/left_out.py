"""One device left out of a card that lists several ("Leave this one out").

The press names the device and the check, and nothing is read off words: the
record is a fact, `left_out:<check>/<kind>` on the entity the card listed it
under, with the moment of the press as its `ts` (`areas/leave_out.py` writes
and removes it, and nothing else does).

**It holds for the outage it was given in, and only while that can be shown**
(`standing`). A device heard since the press, or gone a second time, ends the
record; what cannot be told lists the device again. Home Assistant stamps every
state again when it starts, so a stamp newer than the press is that same outage
only where the recorder (Z-Wave JS, for a dead node) says nothing was heard in
between, and only a restart's stamp dates the record forward (`settle`).

**It covers one check.** The two Zigbee checks are one silence told by its
length, so they share a record (`SAME`), and `dev.unavailable` stands aside for
the device while the outage lasts (`outage_devices`), as it does for every
device on such a card. One left out while it kept dropping off is listed as
soon as it is gone for good. Anything else about the device is reported.

**Never a safety or protected device** (`guarded`): no press, and a record on
one is not read. Asked of every entity on the device, since a card lists a
device by one of them and the protected list may name another.
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger("brain")

PREDICATE = "left_out:"
SOURCE = "person"
# What a device was doing when it was left out: gone, or dropping off and
# coming back. Coming back ends the first and is what the second is.
OFF, DROPPING = "off", "dropping"
# Each check whose card lists devices that stopped answering, with the checks
# whose card would be about the same silence.
SAME = {
    "net.connectivity": ("net.connectivity",),
    "net.silent": ("net.silent", "dev.zha_unseen"),
    "dev.zha_unseen": ("dev.zha_unseen", "net.silent"),
    "dev.zwave_dead": ("dev.zwave_dead",),
}
# What each card is about, in the sentence Knowledge shows.
ABOUT = {
    "net.connectivity": "devices that keep dropping off the network",
    "net.silent": "devices that have gone silent",
    "dev.zha_unseen": "Zigbee devices that have stopped checking in",
    "dev.zwave_dead": "Z-Wave devices the controller calls dead",
}
MAX_DEVICES = 200
MAX_NAME = 120
NOT_HEARD = frozenset({"", "unavailable", "unknown", "none"})


def predicate(check_id: str, kind: str) -> str:
    return f"{PREDICATE}{check_id}/{DROPPING if kind == DROPPING else OFF}"


def names(value) -> bool:
    """Whether a predicate is one only the press may write: a line of the
    memory inbox or an import that carries one is not filed."""
    return str(value or "").strip().lower().startswith(PREDICATE)


def text_of(name: str, check_id: str, kind: str) -> str:
    until = ("until it has stayed connected for three days"
             if kind == DROPPING else "until it answers again")
    return (f"{name} is left out of the card about {ABOUT[check_id]}, {until}. "
            "Anything else about it is still reported.")


def rows() -> list[dict]:
    """``[{id, check, kind, entity, at}]``: every record, newest first."""
    import facts_store  # noqa: PLC0415 — the findings store imports this module
    out = []
    for row in facts_store.export_rows():
        said = str(row.get("predicate") or "")
        check, _, kind = said[len(PREDICATE):].partition("/")
        if (said.startswith(PREDICATE) and row.get("source") == SOURCE
                and check in SAME and kind in (OFF, DROPPING)):
            out.append({"id": str(row.get("id") or ""), "check": check,
                        "kind": kind, "entity": str(row.get("subject") or ""),
                        "at": int(row.get("ts") or 0)})
    return sorted(out, key=lambda r: -r["at"])


# -- the checks' half: pure over a `House` -----------------------------------

SAME_OUTAGE, OVER, UNKNOWN = "same", "over", "unknown"


def _device(house, eid: str) -> str:
    return str((house.device_of(eid) or {}).get("id") or "")


def _records(house) -> list[dict]:
    got = house.snap.get("left_out")
    return got if isinstance(got, list) else []


def _state(house, eid: str) -> str:
    return str((house.states.get(eid) or {}).get("state") or "").lower()


def guarded(house, entity: str, check_id: str, devices=()) -> bool:
    """Whether a safety floor or the protected list names anything on the
    device: every entity of it, and of the registry's other rows for the
    same box (one network address)."""
    from checks import network  # noqa: PLC0415 — network imports this module
    if not entity:
        return True
    box = {str(d) for d in (*devices, _device(house, entity)) if d}
    for ids in network._mac_index(house).values():  # noqa: SLF001
        if box & set(ids):
            box |= set(ids)
    return any(house._never_whole(e, check_id)  # noqa: SLF001
               for e in {entity, *(e for d in box for e in house.on_device(d))})


def _restarted(house, stamp: float) -> bool:
    from checks._util import after_restart  # noqa: PLC0415
    return after_restart(house.snap, stamp) is not None


def _wifi_outage(house, rec: dict) -> tuple[str, bool]:
    """Every entity the device reports by has to be shown gone since before
    the press: its own stamp, or the recorder's where that is newer."""
    from checks import network  # noqa: PLC0415
    from checks._util import parse_ts  # noqa: PLC0415
    dev = _device(house, rec["entity"])
    own = network.own_entities(house, {dev}) if dev else []
    if any(_state(house, e) not in NOT_HEARD for e in own):
        return OVER, False
    gone = [e for e in own if _state(house, e) == "unavailable"]
    if not gone:
        return UNKNOWN, False
    read = (house.snap.get("available") or {}).get("unavailable_since") is True
    began = house.snap.get("unavailable_since") or {}
    known, newer = True, []
    for e in gone:
        live = parse_ts((house.states.get(e) or {}).get("last_changed"))
        if live is not None and live <= rec["at"]:
            continue
        since = parse_ts(began.get(e)) if read else None
        if live is None or not read:
            known = False
        elif since is None or since > rec["at"]:
            # Heard in between, or past what the recorder was asked about.
            return OVER, False
        else:
            newer.append(live)
    return ((SAME_OUTAGE, bool(newer) and all(_restarted(house, t) for t in newer))
            if known else (UNKNOWN, False))


def _dead_node(house, rec: dict) -> tuple[str, bool]:
    """A node the controller called dead before the press, and has not heard
    since: its own stamp, or Z-Wave JS's last word where a restart is newer."""
    from checks import network  # noqa: PLC0415
    from checks._util import parse_ts  # noqa: PLC0415
    state = _state(house, rec["entity"])
    if state in ("alive", "awake", "asleep"):
        return OVER, False
    moved = parse_ts((house.states.get(rec["entity"]) or {}).get("last_changed"))
    if state != "dead" or moved is None:
        return UNKNOWN, False
    dev = _device(house, rec["entity"])
    node = (house.snap.get("zwave_nodes") or {}).get(dev)
    heard = network.zwave_last_seen(house, dev,
                                    node if isinstance(node, dict) else {})
    if heard and heard > rec["at"]:
        return OVER, False
    if moved <= rec["at"]:
        return SAME_OUTAGE, False
    if not _restarted(house, moved):
        return OVER, False
    if heard:
        return SAME_OUTAGE, True
    read = (house.snap.get("available") or {}).get("zwave_nodes") is True
    return (OVER if read else UNKNOWN), False


def _silence(house, rec: dict) -> tuple[str, bool]:
    """The mesh's own record of when it last heard the device, which a
    restart does not touch."""
    from checks import network  # noqa: PLC0415
    from checks._util import parse_ts  # noqa: PLC0415
    dev = _device(house, rec["entity"])
    node = (house.snap.get("zwave_nodes") or {}).get(dev)
    heard = [network.zwave_last_seen(house, dev, node)] \
        if isinstance(node, dict) else []
    heard += [parse_ts(z.get("last_seen"))
              for z in house.snap.get("zha_devices") or []
              if dev and isinstance(z, dict)
              and str(z.get("device_reg_id") or "") == dev]
    if not heard or None in heard:
        return UNKNOWN, False
    return (OVER if max(heard) > rec["at"] else SAME_OUTAGE), False


def standing(house, rec: dict, now: float) -> tuple[str, bool]:
    """``(verdict, stamped again)``: whether what a record was given about is
    the same still, over, or not to be told. Only the first leaves a device
    out, and only the second drops the record. ``stamped again`` is a restart
    seen to have changed nothing but the stamps."""
    if rec["kind"] == DROPPING and rec["check"] == "net.connectivity":
        from checks import network  # noqa: PLC0415
        drops = network.own_drops(house, now).get(_device(house, rec["entity"]))
        if drops is None:
            return UNKNOWN, False
        quiet = now - max([rec["at"], *drops]) > network.RECENT_S
        return (OVER if quiet else SAME_OUTAGE), False
    if rec["check"] == "dev.zwave_dead":
        return _dead_node(house, rec)
    if rec["check"] == "net.connectivity":
        return _wifi_outage(house, rec)
    return _silence(house, rec)


def split(house, entries: list[dict], check_id: str, now: float,
          note: bool = False) -> tuple[list[dict], list[dict]]:
    """``(the entries a card lists, the ones left out of it)``. An entry is
    ``{entity, devices, name, fix}``; one left out carries its record's id."""
    recs = [r for r in _records(house) if check_id in SAME[r["check"]]
            and standing(house, r, now)[0] == SAME_OUTAGE]
    if not recs:
        return list(entries), []
    kept, out = [], []
    for e in entries:
        rec = next((
            r for r in recs
            if (r["entity"] == e["entity"]
                or (_device(house, r["entity"]) or "-") in (e.get("devices") or ()))
            # One that kept dropping and is now gone for good is news.
            and (r["kind"] == OFF or e.get("fix") == "flapping")), None) \
            if e["entity"] else None
        if rec is None or guarded(house, e["entity"], check_id,
                                  e.get("devices") or ()):
            kept.append(e)
            continue
        out.append({**e, "left_out": rec["id"]})
        if note:
            house._note({"kind": "exception", "subject": e["entity"],  # noqa: SLF001
                         "check": check_id, "text": "",
                         "reason": "you left it out of this card until it "
                                   "answers again"})
    return kept, out


def outage_devices(house, now: float) -> set[str]:
    """The devices whose outage somebody left out: `dev.unavailable` stands
    aside for them, as it does for the devices the cards list."""
    return {dev for r in _records(house)
            if r["kind"] == OFF and (dev := _device(house, r["entity"]))
            and standing(house, r, now)[0] == SAME_OUTAGE
            and not guarded(house, r["entity"], r["check"])}


# What a log line says of a device that does not answer, and the words such a
# line is made of besides. A refused, reset or lost connection is not here: a
# device that refuses is on, and one that is lost again and again is dropping.
_GONE_RE = re.compile(
    r"\b(?:offline|unavailable|unreachable|time[sd]?[ -]?out|no route to host|"
    r"not (?:currently )?(?:available|reachable|responding|answering)|"
    r"(?:did|does|is|was) ?(?:not|n't) (?:respond|answer|reply)(?:ing)?|"
    r"no (?:response|answer|reply)|stopped (?:responding|answering)|"
    r"(?:cannot|can't|could not|couldn't|unable to|failed to) "
    r"(?:connect|reach|contact))\b", re.I)
_LENGTH_RE = re.compile(r"\b\d+(?:\.\d+)? ?(?:s|ms|sec|seconds?|times|attempts)\b",
                        re.I)
_FILLER = frozenset(
    "a an the is are was and or to for from of with at on it its after while "
    "when has been currently device devices entity entities node host error "
    "fetching updating polling connecting connection data status state referenced "
    "missing".split())


def only_gone(message: str, names) -> bool:
    """Whether a log line says that one of ``names`` does not answer, and
    nothing besides. Any word this does not know is something else."""
    text = str(message or "")
    if text.endswith(("…", "...")):
        return False    # cut short: the rest cannot be told
    named = 0
    for name in sorted({str(n) for n in names if n}, key=len, reverse=True):
        text, n = re.subn(r"(?<![\w.])" + re.escape(name) + r"(?!\w|\.\w)", " ",
                          text, flags=re.I)
        named += n
    text, says = _GONE_RE.subn(" ", text)
    left = re.findall(r"[^\W_]+", _LENGTH_RE.sub(" ", text).lower())
    return bool(named and says) and set(left) <= _FILLER


def said(out: list[dict]) -> str:
    return f"{len(out)} left out." if out else ""


def fields(house, check_id: str, listed: list[dict], out: list[dict]) -> dict:
    """What a card needs to offer the press on each device it lists, and the
    way back on each it does not."""
    return {
        "devices": [{"entity": e["entity"], "name": e["name"],
                     "kind": DROPPING if e.get("fix") == "flapping" else OFF,
                     **({"keep": True} if guarded(
                         house, e["entity"], check_id, e.get("devices") or ())
                        else {})} for e in listed],
        **({"left_out": [{"entity": e["entity"], "name": e["name"],
                          "id": e["left_out"]} for e in out]} if out else {})}


def settle(snapshot: dict) -> int:
    """After a pass: drop the records whose outage is over, and date the ones
    a restart stamped again to when the house was read, since after a day
    nothing remembers the restart. Never raises."""
    try:
        now = float(snapshot.get("now") or 0)
        if not now or not snapshot.get("left_out"):
            return 0
        import facts_store  # noqa: PLC0415
        from checks._util import House  # noqa: PLC0415
        house = House(snapshot)
        # Not one pressed again while this pass was reading the house.
        held = {(r["id"], r["at"]) for r in rows()}
        ended = []
        for rec in _records(house):
            verdict, stamped = standing(house, rec, now)
            if (rec["id"], rec["at"]) not in held:
                continue
            if verdict == OVER:
                ended.append(rec["id"])
            elif stamped and now > rec["at"]:
                facts_store.redate(rec["id"], now)
        return facts_store.forget_ids(ended)
    except Exception as exc:  # noqa: BLE001 — the next pass does it
        log.warning("could not read which left-out devices came back: %s", exc)
        return 0


# -- the findings store's half ------------------------------------------------

def clean(entry: dict) -> dict:
    """``devices`` and ``left_out`` of a check's row, or nothing."""
    out = {}
    for key, extra in (("devices", "kind"), ("left_out", "id")):
        kept = [{"entity": str(d.get("entity") or "")[:255],
                 "name": str(d.get("name") or "")[:MAX_NAME],
                 extra: str(d.get(extra) or "")[:64],
                 **({"keep": True} if d.get("keep") is True else {})}
                for d in (entry.get(key) if isinstance(entry.get(key), list) else [])
                if isinstance(d, dict)][:MAX_DEVICES]
        if kept:
            out[key] = kept
    return out


def _ids(row: dict, *keys: str) -> set[str]:
    return {d["entity"] for k in keys for d in row.get(k) or ()}


def pressed(cur: dict, entry: dict) -> bool:
    """Whether a re-report differs by who was left out, and names nothing the
    row did not: somebody's press, never news about the house."""
    return (_ids(cur, "left_out") != _ids(entry, "left_out")
            and _ids(entry, "devices", "left_out")
            <= _ids(cur, "devices", "left_out"))


def refresh(cur: dict, entry: dict) -> bool:
    """Bring a stored row's two lists up to date. A look's own title and step
    are about the devices it was shown, so they go when who is left out does."""
    new, old = clean(entry), clean(cur)
    if new == old:
        return False
    if _ids(new, "left_out") != _ids(old, "left_out"):
        cur.pop("claim", None)
        if cur.get("fix_by") in ("resident", "triage"):
            cur.update(fix=entry.get("fix") or "", fix_by="")
    for key in ("devices", "left_out"):
        cur.pop(key, None)
    cur.update(new)
    return True


def offered(row: dict) -> bool:
    """Whether a row lists several devices, so one of them can be left out."""
    return (str(row.get("source") or "").removeprefix("check:") in SAME
            and len(row.get("devices") or ()) + len(row.get("left_out") or ()) > 1)
