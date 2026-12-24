"""Long-term statistics nothing uses any more, and meters whose history jumped.

Home Assistant keeps an entity's statistics for ever, also after the entity is
gone, and a counter that rolls over leaves one hour in a meter's history that
no house could have used. brAIn's own two actions find and mend both
(`brain.clear_orphaned_statistics`, `brain.heal_statistic_spikes`), and nothing
ever ran them. `look` runs them as a preview, once a month, and keeps what they
said; `sys.old_statistics` files one card from that, the press on it carries
out `plan`, and the weekly report says the counts (`week_line`).

**Nothing is deleted without the card's Apply.** History that is deleted does
not come back, so this is not on `healing`'s list, no timer reaches it, and
its plan waits for that press under No limits too (`server._store_plan`).

**Gone means gone for a month** (`_still_written`). An entity somebody wrote in
YAML has no registry row, so while its integration is failing it looks exactly
like one that was removed. One that wrote a row in the last month is left out,
and a disabled one is counted apart, because it can be switched on again.

**A fall is a fault only in a meter that cannot fall.** A `total` meter may
count down (a net meter does), so there only a counter glitch is a jump.

**Apply deletes what the card counted** (`digest`). The ids stay in this file,
not on the card: the plan carries their number and a digest of them, and one
made before the next look found something else is refused.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import atomic_write
import automation_writer

SOURCE = "check:sys.old_statistics"
STORE = os.environ.get("BRAIN_OLD_STATISTICS_FILE", os.path.join(
    os.environ.get("BRAIN_DATA_DIR", "/data"), "old_statistics.json"))

DAY_S = 86400
LOOK_S = 30 * DAY_S
# While its card is open the answer is asked for again each day, so a clean-up
# done by hand clears it.
RELOOK_S = 20 * 3600
# Below this the statistics of removed entities cost nothing worth a card.
MIN_GONE = 10
HEAL_DAYS = 35
MAX_METERS = 100
# How many ids one call carries.
BATCH = 200
# `power_tools.GLITCH_STEP`: a counter that rolled over.
GLITCH_STEP = 2 ** 29
# A step smaller than this in its meter's own unit is rounding, not a jump.
SMALL = {"Wh": 1000.0, "L": 1000.0, "gal": 100.0, "ft³": 10.0}


def load() -> dict:
    try:
        data = json.loads(Path(STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    done = data.get("cleaned") if isinstance(data.get("cleaned"), dict) else {}
    return {"at": float(data.get("at") or 0), "cleaned": done,
            **{k: [str(e) for e in data.get(k) or [] if isinstance(e, str)]
               for k in ("removed", "disabled", "spiked")}}


def digest(ids) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# The look
# ---------------------------------------------------------------------------

def _carded() -> bool:
    import findings_store  # noqa: PLC0415 — only a due look asks

    return any(f.get("source") == SOURCE
               and f.get("status") in findings_store.CLEARABLE
               for f in findings_store.list_all())


def due(kept: dict, now: float) -> bool:
    age = now - kept["at"]
    return not 0 <= age < LOOK_S or (age >= RELOOK_S and _carded())


async def _still_written(session, ids: list[str], now: float) -> set[str]:
    """Those of `ids` with a statistics row in the last month."""
    import ha_data  # noqa: PLC0415 — the panel's Core client

    out: set[str] = set()
    start = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - LOOK_S))
    for i in range(0, len(ids), BATCH):
        [answer] = await ha_data._ws_calls(session, [{
            "type": "recorder/statistics_during_period", "start_time": start,
            "statistic_ids": ids[i:i + BATCH], "period": "day"}])
        if not answer.get("ok"):
            raise ha_data.NoAnswer(str(answer.get("error") or "")
                                   or "Home Assistant did not hand over its statistics")
        out |= {sid for sid, rows in (answer.get("result") or {}).items() if rows}
    return out


def _jumped(spikes: list, state_class: str, unit: str) -> bool:
    changes = [float(s.get("change") or 0) for s in spikes
               if isinstance(s, dict)]
    if state_class != "total_increasing" and any(
            abs(c) < GLITCH_STEP for c in changes):
        return False
    return any(abs(float(s.get("adjustment") or 0)) >= SMALL.get(unit, 1.0)
               for s in spikes if isinstance(s, dict))


async def look(session, snap: dict, now: float) -> dict:
    """What there is to clean up: the last look, or a new one when it is due.
    Raises when Home Assistant would not say."""
    kept = load()
    if not due(kept, now):
        return kept
    import aiohttp  # noqa: PLC0415 — absent from the test environment
    import ha_data  # noqa: PLC0415

    from checks import audit  # noqa: PLC0415 — the checks import this module

    found = await ha_data.call_with_response(
        "brain", "clear_orphaned_statistics",
        {"dry_run": True, "include_disabled": True}, timeout=60)
    patterns = automation_writer.protected_patterns()
    rows = [o for o in found.get("orphans") or [] if isinstance(o, dict)
            and not automation_writer.is_protected(
                str(o.get("statistic_id") or ""), patterns)]
    ids = [str(o["statistic_id"]) for o in rows]
    live = await _still_written(session, ids, now) if ids else set()

    spiked = []
    states = snap.get("states") or {}
    meters = dict.fromkeys(
        sid for field, sid in audit.energy_stats(
            (snap.get("energy_prefs") or {}).get("prefs"))
        if field in audit._TOTAL_FIELDS and ":" not in sid and sid in states
        and not automation_writer.is_protected(sid, patterns))
    for sid in list(meters)[:MAX_METERS]:
        try:
            said = await ha_data.call_with_response(
                "brain", "heal_statistic_spikes",
                {"statistic_id": sid, "days": HEAL_DAYS, "dry_run": True},
                timeout=60)
        except aiohttp.ClientResponseError:
            continue            # refused for this one: it keeps no sum
        attrs = states[sid].get("attributes") or {}
        if _jumped(said.get("spikes") or [], str(attrs.get("state_class") or ""),
                   str(said.get("unit") or "")):
            spiked.append(sid)

    kept.update(
        at=now, spiked=sorted(spiked),
        removed=sorted(str(o["statistic_id"]) for o in rows
                       if not o.get("disabled") and o["statistic_id"] not in live),
        disabled=sorted(str(o["statistic_id"]) for o in rows
                        if o.get("disabled") and o["statistic_id"] not in live))
    atomic_write.write_json(Path(STORE), kept)
    return kept


# ---------------------------------------------------------------------------
# Saying it
# ---------------------------------------------------------------------------

async def for_snapshot(session, snap: dict, now: float, looking: bool) -> dict:
    """What a house snapshot carries: a new look when this pass may make one
    (``looking``), else the last one. Raises with the reason when there is
    nothing to read."""
    if not looking:
        kept = load()
        if not kept["at"]:
            raise RuntimeError("the next checks pass looks for them")
        return kept
    if not (snap["available"].get("energy_prefs")
            and snap["available"].get("states")):
        import ha_data  # noqa: PLC0415 — the panel's Core client
        raise ha_data.NoAnswer("the Energy dashboard's settings or the states "
                               "were not read")
    return await look(session, snap, now)


def worth_a_card(kept: dict) -> bool:
    return len(kept["removed"]) >= MIN_GONE or bool(kept["spiked"])


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def change(kept: dict, disabled: bool = False) -> str:
    """What the press does, in the words the card and the plan both show."""
    gone, off = len(kept["removed"]), len(kept["disabled"]) if disabled else 0
    parts = []
    if gone or off:
        whose = " and ".join(p for p in (
            _count(gone, "removed entity", "removed entities") if gone else "",
            _count(off, "disabled one" if gone else "disabled entity",
                   "disabled ones" if gone else "disabled entities")
            if off else "") if p)
        parts.append(f"delete the long-term history of {whose}")
    if kept["spiked"]:
        parts.append("take the impossible jumps out of the history of "
                     + _count(len(kept["spiked"]), "meter", "meters"))
    said = " and ".join(parts)
    return said[:1].upper() + said[1:] + "." if said else ""


def week_line(now: float, since: float, answered: bool) -> str:
    """The weekly report's line, or "": what was cleaned up this week, else
    what there is to clean up. ``answered``: no card is on the list, so
    nothing offers to."""
    kept = load()
    done = kept["cleaned"]
    if since < float(done.get("at") or 0) <= now:
        parts = [p for p in (
            f"the history of {_count(int(done['deleted']), 'entity', 'entities')} "
            "no longer in use was deleted" if done.get("deleted") else "",
            "impossible jumps were taken out of "
            + _count(int(done["mended"]), "meter", "meters")
            if done.get("mended") else "") if p]
        return ("Old statistics: " + ", and ".join(parts) + ".") if parts else ""
    if answered or not worth_a_card(kept):
        return ""
    parts = []
    if kept["removed"]:
        parts.append("Home Assistant still keeps long-term history for "
                     + _count(len(kept["removed"]), "entity", "entities")
                     + " it no longer has"
                     + (f" and {len(kept['disabled'])} that "
                        + ("is" if len(kept["disabled"]) == 1 else "are")
                        + " disabled" if kept["disabled"] else ""))
    if kept["spiked"]:
        parts.append(_count(len(kept["spiked"]), "energy meter has",
                            "energy meters have")
                     + " impossible jumps in the history")
    return "Old statistics: " + ", and ".join(parts) + "."


# ---------------------------------------------------------------------------
# Doing it
# ---------------------------------------------------------------------------

def plan(finding: dict, said: str) -> dict | None:
    """The plan for this check's own card, built without a model. None for any
    other row, and when the person wrote a change of their own."""
    import plan_ops  # noqa: PLC0415 — the one validator of an op

    if finding.get("source") != SOURCE:
        return None

    def same(text) -> bool:
        return " ".join(said.split()) == " ".join(str(text or "").split())

    choices = finding.get("fix_choices") or []
    with_disabled = len(choices) == 2 and same(choices[1].get("change"))
    if said and not with_disabled and not same(finding.get("fix")):
        return None
    kept = load()
    words = change(kept, with_disabled)
    if not words:
        return {"can_fix": False, "needs_you": False, "steps": [], "ops": [],
                "risk": "", "summary": "There is nothing left to clean up. This "
                "card goes at the next look."}
    ops: list[dict] = []
    if kept["spiked"]:
        ops.append({"op": "clean_statistics", "heal": kept["spiked"]})
    ids = kept["removed"] + (kept["disabled"] if with_disabled else [])
    if ids:
        ops.append({"op": "clean_statistics", "clear": len(ids),
                    "disabled": with_disabled, "digest": digest(ids)})
    ops = plan_ops.clean_ops(ops, own=True)
    return {"can_fix": True, "needs_you": False, "ops": ops,
            "steps": [describe(op) for op in ops], "summary": words,
            "risk": ("Deleted history does not come back. Nothing that is in "
                     "use loses any." if ids else
                     "The totals after each jump change by its size, and that "
                     "cannot be undone."),
            "verify_by": {"kind": "finding_clears", "hours": 24}}


async def carry_out(op: dict, call) -> str:
    """One `clean_statistics` op through `call(domain, service, data)`. Raises
    with the reason when it may not run or Home Assistant refuses."""
    kept = load()
    if op.get("heal"):
        for sid in op["heal"]:
            await call("brain", "heal_statistic_spikes", {
                "statistic_id": sid, "days": HEAL_DAYS, "dry_run": False})
        done = {"mended": len(op["heal"])}
    else:
        ids = kept["removed"] + (kept["disabled"] if op.get("disabled") else [])
        if digest(ids) != op.get("digest"):
            raise RuntimeError("what there is to clean up has changed since "
                               "this plan was made; ask for a new plan")
        for i in range(0, len(ids), BATCH):
            await call("brain", "clear_orphaned_statistics", {
                "statistic_id": ids[i:i + BATCH], "dry_run": False,
                "include_disabled": bool(op.get("disabled"))})
        done = {"deleted": len(ids)}
    # Looked at again at the next pass; the recorder deletes in its own time.
    was = kept["cleaned"] if time.time() - float(
        kept["cleaned"].get("at") or 0) < DAY_S else {}
    kept.update(at=0, cleaned={**was, **done, "at": time.time()})
    atomic_write.write_json(Path(STORE), kept)
    return describe(op, done=True)


def describe(op: dict, done: bool = False) -> str:
    if op.get("heal"):
        return (("Took" if done else "Take") + " the impossible jumps out of "
                "the history of " + ", ".join(op["heal"]))
    return (("Deleted" if done else "Delete") + " the long-term history of "
            + _count(op["clear"], "entity", "entities") + " no longer in use")
