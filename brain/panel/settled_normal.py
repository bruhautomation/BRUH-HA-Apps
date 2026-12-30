"""What a look found to be normal for one thing, kept past its row.

A look that holds a report because nothing is wrong ("it only reads while the
machine runs") has answered the next one like it too. `same_look` keeps a
verdict while the states are exactly the ones the look saw; a device that came
back for an hour and went again has new states, and was looked at, shown and
put in the brief as news. This keeps the typed answer ("explained", never a
reading of the reason) for the check and the thing it was about.

It stands while the report stays inside what the look saw:

  * the same check on the same thing, naming nothing new, no more severe and
    counting no more;
  * a silence no longer than twice the one it saw, or two days more; a reading
    inside the range its card explained;
  * the thing the look said it rests on still in the state it was in;
  * for `KEPT_S`, and until a person puts the row back.

Never for a thing safety, food, water, heat, a door, a lock or the protected
list keeps (`same_look.floor`), and only for `COVERED`: the checks whose
report is one state or one reading. Outside any of it, a look is made as
always. Nothing here raises.
"""
from __future__ import annotations

import logging
import time

import atomic_write
import began
import corrections
import same_look

log = logging.getLogger("brain.settled_normal")

GONE, READS = "check:dev.unavailable", "check:base.unusual"
COVERED = frozenset({GONE, READS})
KEPT_S = 30 * 86400
MAX_KEPT = 200
LONGER, LONGER_S = 2.0, 2 * 86400
_GUARDS = frozenset({"door", "window", "garage_door", "opening", "safety"})


def _file():
    return same_look._store().FINDINGS_FILE.with_name("normal_looks.json")  # noqa: SLF001


def _read(now: float) -> list[dict]:
    try:
        raw = atomic_write.read_json(_file())
    except (OSError, ValueError):
        return []
    return [r for r in (raw.get("normal") if isinstance(raw, dict) else None) or ()
            if isinstance(r, dict) and now - float(r.get("at") or 0) < KEPT_S]


def _floor(entry: dict) -> str:
    """`same_look.floor`, with the severity a whole silent device always has
    left out: every one of them is filed serious."""
    if entry.get("source") == GONE and entry.get("severity") == "serious":
        entry = {**entry, "severity": "warning"}
    return same_look.floor(entry) or _device_floor(entry["entity_id"])


def _device_floor(eid: str) -> str:
    """The floor under what else is on ``eid``'s device, by domain and class
    (a "water used" reading is no leak sensor): a lock's battery is the lock,
    a smoke detector's its alarm."""
    store = same_look._store()  # noqa: SLF001
    device = store._device_of(eid)  # noqa: SLF001
    for other, named in store._names_now().items() if device else ():  # noqa: SLF001
        if not isinstance(named, dict) or named.get("device") != device:
            continue
        klass = str(named.get("class") or "")
        if (klass in _GUARDS
                or other.split(".", 1)[0] in corrections.FOOD_FLOOR_DOMAINS
                or corrections.named_for_food(other, named.get("name"))
                or corrections.not_news_floor(other, device_class=klass)):
            return "its device guards the house"
    return ""


def _about(entry: dict) -> tuple[str, str]:
    return str(entry.get("source") or ""), str(entry.get("entity_id") or "")


def _start(entry: dict) -> float | None:
    rows = began.clean((entry.get("reported") or {}).get("began"))
    return float(rows[0]["at"]) if rows else None


def _state(eid: str) -> str:
    row = same_look._store().LIVE_STATES.get(eid)  # noqa: SLF001
    return str(row.get("state") or "") if isinstance(row, dict) else ""


def remember(ts: int, rests_on: str = "", now: float | None = None) -> bool:
    """Keep that a look held row ``ts`` because what it reports is normal.
    ``rests_on`` is the entity whose state makes it so, where it named one."""
    try:
        now = time.time() if now is None else float(now)
        store = same_look._store()  # noqa: SLF001
        entry = next((e for e in store._load()  # noqa: SLF001
                      if int(e.get("ts") or 0) == int(ts)), None)
        said = (entry or {}).get("triage") or {}
        if (not entry or entry.get("status") != "held"
                or said.get("verdict") != "held" or said.get("by_record")
                or said.get("elevated_by_person")
                or entry.get("source") not in COVERED
                or not entry.get("entity_id") or _floor(entry)
                # Several readings on one card: its range is the first one's.
                or entry["source"] == READS and len(entry.get("items") or ()) > 1):
            return False
        start, span = _start(entry), entry.get("explained")
        if entry["source"] == GONE and start is None or \
                entry["source"] == READS and not span:
            return False
        row = {k: entry.get(k) for k in ("source", "entity_id", "severity")}
        row.update(
            at=int(now), reason=str(said.get("reason") or ""), v=said.get("v"),
            judged=entry.get("judged") or {
                "named": same_look._named(entry),  # noqa: SLF001
                "details": [str(entry.get("detail") or "")]},
            lasted=int(now - start) if start is not None else 0, range=span)
        rests_on = str(rests_on or "").strip()
        state = _state(rests_on) if rests_on != entry["entity_id"] else ""
        if state and not same_look._NUMBER_RE.match(state):  # noqa: SLF001
            row["rests_on"] = [rests_on, state]
        kept = [r for r in _read(now) if _about(r) != _about(entry)]
        atomic_write.write_json(_file(), {"normal": [*kept, row][-MAX_KEPT:]})
        return True
    except Exception as exc:  # noqa: BLE001 - the next report is looked at
        log.warning("could not keep that a report was normal: %s", exc)
        return False


def said_normal(answer) -> str | None:
    """What a look that set a row aside rests it on ("" for nothing named),
    when it typed that the state is normal; None when it did not."""
    if not isinstance(answer, dict) or answer.get("already") != "explained":
        return None
    return str(answer.get("rests_on") or "").strip()[:255]


def forget(entry: dict) -> None:
    """A person put the row back: their word is the later."""
    try:
        rows = _read(time.time())
        kept = [r for r in rows if _about(r) != _about(entry)]
        if len(kept) != len(rows):
            atomic_write.write_json(_file(), {"normal": kept})
    except Exception as exc:  # noqa: BLE001 - it runs out by itself
        log.warning("could not forget that a report was normal: %s", exc)


def covers(entry: dict, obj: dict, now: float | None = None) -> dict | None:
    """The kept answer ``entry``, as its check reports it now in ``obj``, is
    inside, or None."""
    if entry.get("source") not in COVERED or not entry.get("entity_id"):
        return None
    try:
        now = time.time() if now is None else float(now)
        row = next((r for r in _read(now) if _about(r) == _about(entry)), None)
        if (row is None or _floor(entry)
                or (entry.get("triage") or {}).get("elevated_by_person")
                or same_look._worse(entry, row)  # noqa: SLF001
                or same_look.grew({"triage": {"verdict": "held"},
                                   "judged": row.get("judged")}, obj)):
            return None
        if row.get("rests_on"):
            eid, state = row["rests_on"]
            if _state(eid) != state:
                return None
        if entry["source"] == GONE:
            start, seen = _start(entry), float(row.get("lasted") or 0)
            inside = start is not None and now - start <= max(
                LONGER * seen, seen + LONGER_S)
        else:
            # From the usual to the reading the look saw, and the same now: the
            # live reading has to be in both, so a changed unit is in neither.
            value = float(_state(entry["entity_id"]))
            inside = all(r and min(r) <= value <= max(r)
                         for r in (row.get("range"), obj.get("explained")))
        return row if inside else None
    except Exception as exc:  # noqa: BLE001 - a look is the safe answer
        log.warning("could not read what a look found normal: %s", exc)
        return None


def settle(entry: dict, obj: dict, *, say: bool = True) -> bool:
    """Set a new row aside with what a look found normal before it."""
    row = covers(entry, obj)
    if row is None:
        return False
    entry["status"] = "held"
    entry["triage"] = same_look._store()._clean_triage({  # noqa: SLF001
        "verdict": "held", "reason": row.get("reason"), "at": row.get("at"),
        "v": row.get("v")})
    entry["looked_states"] = same_look.states(entry)
    entry["judged"] = dict(row.get("judged") or {})
    entry.pop("triaging_since", None)
    if say:
        same_look.note("look_normal", entry, str(row.get("reason") or ""))
    return True
