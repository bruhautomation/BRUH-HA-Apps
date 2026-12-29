"""The work you have accepted — a list that outlives the card that raised it.

A finding is brAIn saying *this looks broken*. Every ending it had was a
decision made on the spot: it is fixed, it was never a problem, come back
tomorrow. There was no way to say the one thing people actually say, which
is **yes, that is real, and I will do it** — so a battery that needs
replacing sat on the Findings tab as an open question for as long as it
took to get round to it, and the tab stopped being a list of decisions
waiting on somebody and became a list of chores nobody had a place for.

This is that place. Moving a finding here is its fourth ending: the row is
deleted, the settled key is written so nothing re-raises it, and everything
the card held arrives here as an item. And you can add your own, because a
list that only holds what brAIn noticed is not a list of what needs doing.

Six rules, and the first two are the ones that make it a different thing
from the To-do entity brAIn already shipped.

**An item carries the finding's evidence, never a pointer to it.** The
whole point of the move is that the finding row goes away, so a reference
to it would dangle by construction — the text, the detail, the suggested
fix, the entity and who raised it are copied at the moment of the move and
belong to the item afterwards. That is also what makes a hand-added item
the same kind of thing as a moved one rather than a second-class row.

**The id is minted past what is already taken.** `int(time.time() * 1000)`
is not an id: a checks pass moving three rows in a loop measured four
distinct stamps out of eight adds in `proposals.add`, and two items under
one id means the second press answers the first item. This is the same
guard, in the module that would otherwise repeat the bug.

**Completing writes the memory line the move deliberately did not.** "I
will do this later" says nothing true about the house — the battery is
still flat — so the move settles the key and files no fact. The fact is
written when the thing is actually done, which is when it becomes true,
and it is the same sentence `done` on the Findings tab would have written.

**Dropping an item without doing it puts the problem back in play.** You
decided not to, so it is presumably still there: the settled key is
released and the next checks pass is free to find it again, which is
`clear_resolved`'s own argument — if it really has stopped being true,
nothing comes back. A hand-added item has no key and releases nothing.

**Done items are kept, capped, and counted by nothing.** The Findings tab
refuses an archive because memory is the record, and that rule is about
*decisions*; this is a list of chores, and a chore list that forgets what
you did this week cannot answer "did I already do that". So they stay,
behind a filter that hides at zero, absent from every count, with one
verb — the same shape the Answered filter carries.

**And the store is the panel's**, in `/data`, mirrored to the shared
volume for the integration exactly as the findings store is. Home
Assistant cannot reach the panel's port, so what crosses the gap is a
mirror out and a request back, and there is still one writer.

Stdlib only, so the test suite can import it without the add-on runtime.
"""
from __future__ import annotations

import atomic_write

import functools
import json
import logging
import os
import threading
import time
from pathlib import Path

import personality

log = logging.getLogger("brain.todo")

TODO_FILE = Path(os.environ.get("BRAIN_TODO_FILE", "/data/todo.json"))
# The integration's copy. Derived, never read back, republished on every
# write — the findings mirror's contract, for the findings mirror's reason.
STATE_FILE = Path(os.environ.get(
    "BRAIN_TODO_STATE", "/config/.brain/todo_state.json"))

# Longer than anybody's real list, short enough that a runaway producer
# cannot fill a disk. Oldest open items are never dropped: the cap is
# enforced by refusing the add, because silently losing the bottom of
# somebody's to-do list is the one failure this store must not have.
MAX_OPEN = 200
# What "did I already do that" needs, and no more.
MAX_DONE = 50

MAX_TEXT = 200
MAX_DETAIL = 600
MAX_FIX = 600
MAX_NOTE = 400
# The one line of detail under a moved finding's headline.
MAX_LINE = 160

STATUSES = ("open", "done")
SEVERITIES = ("info", "warning", "serious", "critical")
# Where an item came from. `finding` is a moved card and carries a settled
# key; `hand` is one somebody typed and carries none — which is the whole
# difference dropping one has to know about.
ORIGINS = ("finding", "hand")

_LOCK = threading.RLock()
# `findings_store._CHANGING`'s twin: what a change cannot read, it may not
# write over.
_CHANGING = threading.local()


def _mutates(fn):
    """Serialise writers, and republish the mirror after every one.

    Hooked here rather than at the call sites so no code path can change
    the store without the integration seeing it — `findings_store._write`'s
    arrangement, for the same reason.
    """
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _LOCK:
            outer = getattr(_CHANGING, "on", False)
            _CHANGING.on = True
            try:
                result = fn(*args, **kwargs)
            finally:
                _CHANGING.on = outer
            publish_state()
            return result
    return wrapper


def _load() -> list[dict]:
    raw = atomic_write.read_json(TODO_FILE,
                                 for_write=getattr(_CHANGING, "on", False))
    if not isinstance(raw, list):
        return []
    return [r for r in raw if isinstance(r, dict)]


def _write(items: list[dict]) -> None:
    TODO_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_write.write_json(TODO_FILE, items)
    hook = ON_WRITE
    if hook is not None:
        try:
            hook()
        except Exception as exc:  # noqa: BLE001 — a mirror, never the write
            log.debug("the to-do store's write hook failed: %s", exc)


# `findings_store.ON_WRITE`'s twin: told after every write, so the panel's
# Morph `cases.json` knows the list moved. A flag-setter, never raised.
ON_WRITE = None


def _clean(value, cap: int) -> str:
    return str(value or "").strip()[:cap]


def _shape(entry: dict) -> dict:
    """One stored row, in the shape every reader gets."""
    status = entry.get("status")
    if status not in STATUSES:
        status = "open"
    severity = entry.get("severity")
    if severity not in SEVERITIES:
        severity = "warning"
    # As serious as the most serious report in it. The stored one stays its
    # own, so a report taken back out (`unmerge`) takes its weight with it.
    severity = max([severity, *(r["severity"] for r in _also(entry.get("also"))
                                if r.get("severity"))], key=SEVERITIES.index)
    origin = entry.get("origin")
    if origin not in ORIGINS:
        origin = "hand"
    return {
        "id": int(entry.get("id") or 0),
        "text": _clean(entry.get("text"), MAX_TEXT),
        "detail": _clean(entry.get("detail"), MAX_DETAIL),
        "fix": _clean(entry.get("fix"), MAX_FIX),
        "entity_id": _clean(entry.get("entity_id"), 120),
        "severity": severity,
        "origin": origin,
        # Who raised it, carried from the finding so the scorecard and the
        # tab can both still say where this came from once the row is gone.
        "source": _clean(entry.get("source"), 64),
        "source_title": _clean(entry.get("source_title"), 120),
        # What the settled ledger has under suppression on this item's
        # behalf. Dropping the item is what releases it; nothing else here
        # ever touches the ledger.
        "finding_key": _clean(entry.get("finding_key"), 240),
        "run_id": _clean(entry.get("run_id"), 120),
        "status": status,
        "added_at": int(entry.get("added_at") or 0),
        "done_at": int(entry.get("done_at") or 0),
        "note": _clean(entry.get("note"), MAX_NOTE),
        # When the check that filed it said it was not done after all.
        "came_back": int(entry.get("came_back") or 0),
        # A finding about this item's entity that was NOT filed because the
        # item is open (`findings_store.add_many`): when it was last seen,
        # how many times, and what the report said. The To Do row says so,
        # because a chore nobody has got round to that the house keeps
        # reporting is worth a line, and a second card for it is not.
        "seen_again_at": int(entry.get("seen_again_at") or 0),
        "seen_again": int(entry.get("seen_again") or 0),
        "seen_again_text": _clean(entry.get("seen_again_text"), MAX_TEXT),
        # Appended only for an item that carries them, so an item written
        # before they existed is the dict it always was. `claim` is the
        # finding's own text when `text` is its To Do sentence — what the
        # settled ledger's entry is still called — and `from_case` the case
        # id it was moved from (`f:<ts>`), which Morph reads as `origin`.
        **({"claim": _clean(entry.get("claim"), MAX_TEXT)}
           if entry.get("claim") else {}),
        **({"from_case": _clean(entry.get("from_case"), 40)}
           if entry.get("from_case") else {}),
        # The one line under the headline when the finding's producer wrote
        # it (`todo_line`: a check that knows its device and its job). An
        # item without it is worded on read from its own words and its fix
        # (`findings_store.todo_item_parts`). The `line` key 5.2.4 stored
        # is not kept: it was cut out of free text, and wrong (#879).
        **({"todo_line": _clean(entry.get("todo_line"), MAX_LINE)}
           if entry.get("todo_line") else {}),
        # brAIn had looked into the finding it was made from, which is what
        # its source says (`known_from`).
        **({"looked_into": True} if entry.get("looked_into") else {}),
        # When what it is about is over (the finding's `valid_until`: a
        # near-freezing night), so the list does not hold last month's
        # night (`upkeep`). 0 / absent: it never lapses by itself.
        **({"valid_until": int(entry.get("valid_until") or 0)}
           if int(entry.get("valid_until") or 0) > 0 else {}),
        # The device the item is about (the registry's, off the panel's
        # names map), so a second report about the same device joins this
        # item rather than becoming a second one (`add`, `upkeep`).
        **({"device": _clean(entry.get("device"), 64)}
           if entry.get("device") else {}),
        # Reports about the same device folded into this item: each one's
        # words and the settled key it holds, released or settled with the
        # item's own (`keys_of`).
        **({"also": _also(entry.get("also"))}
           if entry.get("also") else {}),
        # The reading that ends the hold this item keeps on its entity's
        # reports (#1864): `below` the level a battery must fall to, `from`
        # where it stood. Until then a report about the entity is the chore
        # said again (`open_entities`); once it falls there, `worse_at` is
        # stamped and the next report is filed as a card.
        **({"worse": _worse(entry.get("worse"))}
           if _worse(entry.get("worse")) else {}),
        **({"worse_at": int(entry.get("worse_at") or 0),
            "worse_text": _clean(entry.get("worse_text"), MAX_TEXT)}
           if int(entry.get("worse_at") or 0) > 0 else {}),
        # The passes in a row its check found it put right (`note_clean`).
        **({"clean": _clean_run(entry.get("clean"))}
           if _clean_run(entry.get("clean")) else {}),
        # The report was a device giving no reading, by its own evidence.
        **({"gone": True} if entry.get("gone") is True else {}),
        # Since when that device has been working again (`note_working`): the
        # row says that in place of the job, until somebody clears it or the
        # device goes quiet again.
        **({"working_since": int(entry.get("working_since") or 0)}
           if status == "open" and int(entry.get("working_since") or 0) > 0 else {}),
        # What its report said was quiet, each with its device's other
        # entities, as the last pass found it (`note_working`), and which of
        # several are working again.
        **({"quiet": _quiet(entry.get("quiet")),
            "quiet_at": int(entry.get("quiet_at") or 0)}
           if status == "open" and _quiet(entry.get("quiet")) else {}),
        **({"back": {str(k): int(v) for k, v in entry["back"].items()}}
           if status == "open" and isinstance(entry.get("back"), dict)
           and entry["back"] else {}),
        # The entities its report is about where that is not `entity_id`: the
        # devices that no longer start an automation.
        **({"things": [str(e)[:255] for e in entry["things"]][:MAX_THINGS]}
           if isinstance(entry.get("things"), list) and entry["things"] else {}),
        # Reports somebody took back out: never folded in again.
        **({"apart": [str(k)[:240] for k in entry["apart"]][:MAX_APART]}
           if isinstance(entry.get("apart"), list) and entry["apart"] else {}),
        # What closed it when no person did (`CLOSED_BY`), and when somebody
        # put one of those back: it is theirs to end from then on.
        **({"closed_by": entry["closed_by"]}
           if status == "done" and entry.get("closed_by") in CLOSED_BY else {}),
        **({"kept": int(entry.get("kept") or 0)}
           if int(entry.get("kept") or 0) > 0 else {}),
    }


# How an item ends with nobody pressing anything: the check that filed it
# finds it put right (`note_clean`), or the date it was about has passed
# (`upkeep`).
CLOSED_BY = ("check", "date")


MAX_THINGS = 12
MAX_APART = 20


def _quiet(value) -> dict[str, list[str]]:
    return {str(k)[:255]: [str(e)[:255] for e in v][:MAX_THINGS]
            for k, v in list((value if isinstance(value, dict) else {}).items())
            [:MAX_THINGS] if isinstance(v, list)}


def _clean_run(value) -> dict:
    """``{"n": passes counted, "at": the last, "heard": epoch}``, or {}."""
    if not isinstance(value, dict) or not int(value.get("n") or 0):
        return {}
    return {k: int(value.get(k) or 0) for k in ("n", "at", "heard")}


def _worse(value) -> dict:
    """A stored worse trigger, cleaned: ``{"entity", "below", "from"}``, or
    {} when there is none."""
    if not isinstance(value, dict):
        return {}
    eid = _clean(value.get("entity"), 120)
    try:
        below = float(value.get("below"))
    except (TypeError, ValueError):
        return {}
    if "." not in eid:
        return {}
    out = {"entity": eid, "below": below}
    try:
        out["from"] = float(value["from"])
    except (KeyError, TypeError, ValueError):
        pass
    return out


MAX_ALSO = 5
# What a folded report said beside its headline, kept with it.
ALSO_SAID = {"detail": MAX_DETAIL, "fix": MAX_FIX, "note": MAX_NOTE,
             "seen_again_text": MAX_TEXT}
# How far under where it stood when the item was made a reading must fall
# before the trigger counts it (`findings_store.WORSE_DROP`'s rule: a
# reading that wobbles a point or two is the same battery).
WORSE_DROP = 3


def _also(rows) -> list[dict]:
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not str(row.get("text") or "").strip():
            continue
        out.append({"text": _clean(row.get("text"), MAX_TEXT),
                    "claim": _clean(row.get("claim"), MAX_TEXT),
                    "finding_key": _clean(row.get("finding_key"), 240),
                    "entity_id": _clean(row.get("entity_id"), 120),
                    **{k: _clean(row.get(k), cap) for k, cap in ALSO_SAID.items()
                       if _clean(row.get(k), cap)},
                    **({"severity": row["severity"]}
                       if row.get("severity") in SEVERITIES else {}),
                    **({"gone": True} if row.get("gone") is True else {}),
                    # The item it was, or would have been, and when and why
                    # it was joined to this one (`split` puts it back).
                    **({"was": row["was"], "joined_at": int(
                        row.get("joined_at") or 0)}
                       if isinstance(row.get("was"), dict) else {})})
    return out[:MAX_ALSO]


def keys_of(item: dict) -> list[tuple[str, str]]:
    """`(finding key, claim)` for every report this item holds settled: its
    own and each folded one's, so Done, Ignore and a drop end them all."""
    item = item or {}
    out = []
    if item.get("finding_key"):
        out.append((item["finding_key"], item.get("claim") or item.get("text") or ""))
    for row in item.get("also") or []:
        if row.get("finding_key"):
            out.append((row["finding_key"], row.get("claim") or row.get("text") or ""))
    return out


def _next_id(items: list[dict], now: float | None = None) -> int:
    """A millisecond, bumped past anything already taken.

    `int(time.time() * 1000)` alone is not an id. A checks pass moving
    several rows in one loop does each add well inside a millisecond, and
    two items under one id is not cosmetic: every press on this tab keys
    on it, so the second of a pair would answer the first. `proposals.add`
    shipped without this guard and `intents.note` had carried it since it
    was written — a rule that exists in one module and not in its sibling
    is a rule nobody can see is missing.
    """
    stamp = int((now if now is not None else time.time()) * 1000)
    taken = {int(e.get("id") or 0) for e in items}
    while stamp in taken:
        stamp += 1
    return stamp


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def listing() -> dict:
    """Everything the To-do tab reads, and the only thing it reads."""
    items = [_shape(e) for e in _load()]
    open_items = [i for i in items if i["status"] == "open"]
    done = [i for i in items if i["status"] == "done"]
    # One that asks for nothing any more is read after the ones that do.
    open_items.sort(key=lambda i: (bool(i.get("working_since")), -SEVERITIES.index(i["severity"]),
                                   i["added_at"]))
    done.sort(key=lambda i: -(i["done_at"] or i["added_at"]))
    return {
        "items": open_items,
        "done": done[:MAX_DONE],
        # What a badge means here: things you have agreed to do and have
        # not done. A finished chore is waiting on nobody.
        "open": len(open_items),
        "done_count": len(done),
    }


def get(item_id: int) -> dict | None:
    for entry in _load():
        if int(entry.get("id") or 0) == int(item_id):
            return _shape(entry)
    return None


def open_entities() -> dict[str, int]:
    """`{entity id: item id}` for the open items that name an entity.

    What `findings_store.add_many` asks before filing a row: a report about
    an entity somebody has already put on this list is a chore they agreed
    to, not a new decision. A list that cannot be read answers `{}` —
    holding back nothing, the direction in which being wrong shows a card.
    """
    out: dict[str, int] = {}
    for entry in _load():
        item = _shape(entry)
        # An item whose reading fell past its trigger holds nothing: the
        # thing got worse, and that is a card again (#1864).
        if item["status"] == "open" and item["entity_id"] \
                and not item.get("worse_at"):
            out.setdefault(item["entity_id"], item["id"])
    return out


@_mutates
def wake_worse(states, now: float | None = None) -> list[dict]:
    """Stamp the open items whose reading fell to their trigger (#1864).

    ``states`` is the snapshot a checks pass already read. An item with a
    `worse` trigger is woken when its entity reads at or under ``below``;
    then `open_entities` stops holding its entity, so the next report is
    filed as a card and says it got worse. The item stays on the list: the
    chore is still the chore. A reading that wobbles above the level, or an
    entity that does not report a number, wakes nothing. Returns the items
    woken."""
    if not isinstance(states, dict) or not states:
        return []
    stamp = int(now if now is not None else time.time())
    items = _load()
    woken = []
    changed = False
    for entry in items:
        trigger = _worse(entry.get("worse"))
        if (not trigger or entry.get("status", "open") != "open"
                or int(entry.get("worse_at") or 0) > 0):
            continue
        st = states.get(trigger["entity"])
        raw = str(st.get("state") or "") if isinstance(st, dict) else ""
        try:
            level = float(raw.strip().rstrip("%"))
        except ValueError:
            continue
        if "from" not in trigger:
            # Where it stood on the first pass after the item was made: an
            # item made already under the level wakes only when it falls
            # further (`WORSE_DROP`), the battery check's own rule.
            entry["worse"] = {**trigger, "from": level}
            changed = True
            trigger = entry["worse"]
        if level > trigger["below"] or level > trigger["from"] - WORSE_DROP:
            continue
        unit = str(((st.get("attributes") or {}).get("unit_of_measurement"))
                   or "") if isinstance(st, dict) else ""
        entry["worse_at"] = stamp
        entry["worse_text"] = (f"It got worse: it now reads {level:g}"
                               f"{unit if unit == '%' else ' ' + unit if unit else ''}"
                               ", so brAIn raises it again.")
        woken.append(_shape(entry))
    if woken or changed:
        _write(items)
    return woken


@_mutates
def seen_again(item_id: int, text: str = "",
               now: float | None = None) -> dict | None:
    """Note on an open item that the house reported its problem again.

    Returns the item as it now is, or None if it is gone or finished — a
    finished chore is not one a report can be held for.
    """
    items = _load()
    found = None
    for entry in items:
        if int(entry.get("id") or 0) != int(item_id):
            continue
        if entry.get("status", "open") != "open":
            return None
        entry["seen_again_at"] = int(now if now is not None else time.time())
        entry["seen_again"] = int(entry.get("seen_again") or 0) + 1
        if str(text or "").strip():
            entry["seen_again_text"] = _clean(text, MAX_TEXT)
        _unsettle_runs(entry)
        found = _shape(entry)
        break
    if found is None:
        return None
    _write(items)
    return found


def counts() -> dict:
    """`open` is every open item the store holds; `shown` is what the To Do
    section lists (open and not snoozed) — the To Do count."""
    listed = listing()
    return {"open": listed["open"], "done": listed["done_count"],
            "shown": shown()["open"]}


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

@_mutates
def add(text: str, *, detail: str = "", fix: str = "", entity_id: str = "",
        severity: str = "warning", origin: str = "hand", source: str = "",
        source_title: str = "", finding_key: str = "", run_id: str = "",
        now: float | None = None, claim: str = "",
        from_case: str = "", todo_line: str = "",
        valid_until: int = 0, device: str = "",
        worse: dict | None = None,
        device_of: dict | None = None,
        looked_into: bool = False, gone: bool = False,
        things: list | None = None, about=None) -> dict | None:
    """Put something on the list. Returns the item, or None if it is not one.

    ``worse`` (`{"entity", "below", "from"}`) is the reading that ends the
    hold the item keeps on its entity's reports (#1864): a battery that
    falls to ``below`` is news again, a few points lower is the same chore.

    A blank line is not a chore, and neither is one past the cap: the add
    is refused rather than making room, because the room would be made by
    dropping something somebody else put there.

    A report moved here about a device an open item from a report is
    already about (the same `device`, else the same entity) joins that
    item instead (#1824: two chores about one remote): the item is
    returned with `merged` set, and nothing new is listed. A person's own
    item is never joined to or from, and neither is a report about a moment
    (``valid_until``) or an item that holds one: its date is the item's
    own, so it lapses by itself and takes nothing undated with it (#1988).

    ``device_of`` (``{entity id: device id}``, the panel's names map) is
    how an item that knows only its entity is matched to a report that
    knows its device, either way round (#2438: two chores about one
    remote, one filed on the remote's entity and one on the device).
    ``about`` (`chore_devices.about` over the names map) says every device an
    item is about: a report joins only an item that covers all of its own.
    """
    device_of = device_of or {}
    text = _clean(text, MAX_TEXT)
    if not device and entity_id:
        device = str(device_of.get(entity_id) or "")
    if not text:
        return None
    items = _load()
    fresh = _shape({
        "id": _next_id(items, now),
        "text": text,
        "detail": detail,
        "fix": fix,
        "entity_id": entity_id,
        "severity": severity,
        "origin": origin,
        "source": source,
        "source_title": source_title,
        "finding_key": finding_key,
        "run_id": run_id,
        "status": "open",
        "added_at": int(now if now is not None else time.time()),
        "claim": claim if claim and claim != text else "",
        "from_case": from_case,
        "todo_line": todo_line,
        "valid_until": valid_until,
        "device": device,
        "worse": worse or {},
        "looked_into": looked_into,
        "gone": gone,
        "things": things or [],
    })
    if origin == "finding" and (device or entity_id or things) \
            and not int(valid_until or 0):
        for entry in items:
            if (entry.get("status", "open") == "open"
                    and entry.get("origin") == "finding"
                    and not int(entry.get("valid_until") or 0)
                    and _covers(entry, fresh, about, _same_thing(
                        entry, device, entity_id, device_of))):
                also = _also(entry.get("also"))
                if finding_key and (entry.get("finding_key") == finding_key or any(
                        a["finding_key"] == finding_key for a in also)):
                    # Already held here: nothing to add, and nothing for
                    # the move's Undo to take back out (`unmerge`).
                    return {**_shape(entry), "merged": "held"}
                if len(also) >= MAX_ALSO:
                    # No room to hold its key: another item about it, or
                    # one of its own, rather than a report whose key
                    # nothing would end.
                    continue
                also.append({"text": text, "claim": claim or text,
                             "finding_key": finding_key,
                             "entity_id": entity_id, "gone": gone,
                             "detail": detail, "fix": fix, "severity": severity,
                             "was": fresh, "joined_at": fresh["added_at"]})
                entry["also"] = also
                _unsettle_runs(entry)
                _write(items)
                return {**_shape(entry), "merged": True}
    if len([e for e in items if e.get("status", "open") == "open"]) >= MAX_OPEN:
        return None
    items.append(fresh)
    _write(_pruned(items))
    return fresh


def _unsettle_runs(entry: dict) -> None:
    """What was found about an item before something new was said about it."""
    for key in ("clean", "working_since", "quiet", "quiet_at", "back", "heard",
                "power", "must", "reported"):
        entry.pop(key, None)


def _same_quiet(one: dict, other: dict) -> dict[str, str]:
    """``{entity: entity}`` for each device two items both know was quiet."""
    return {a: b for a, mine in (one.get("quiet") or {}).items()
            for b, theirs in (other.get("quiet") or {}).items()
            if set(mine) & set(theirs)}


def _mark_whole(entry: dict) -> None:
    """`working_since`, off which of its devices are back."""
    quiet, back = entry.get("quiet") or {}, entry.get("back") or {}
    if quiet and set(back) == set(quiet):
        entry["working_since"] = entry.get("working_since") or max(back.values())
    else:
        entry.pop("working_since", None)


def _covers(entry: dict, other: dict, about, same: bool) -> bool:
    """Whether everything ``other`` is about, ``entry`` is about too. ``same``
    is the answer where nothing says what either is about."""
    if (other.get("finding_key") in (entry.get("apart") or ())
            or entry.get("finding_key") in (other.get("apart") or ())):
        return False
    if about and not about.same_job(entry, other):
        return False
    mine, theirs = (set(about(e)) for e in (entry, other)) if about else ((), ())
    return theirs <= mine if mine and theirs else same


def _fold_in(host: dict, entry: dict, now: float) -> bool:
    """Put one open item inside another, whole. False, and nothing moved, when
    not every report it holds fits: no key is left that nothing would settle
    or release."""
    also = _also(host.get("also"))
    rows = [{"text": entry.get("text") or "",
             "claim": entry.get("claim") or entry.get("text") or "",
             "finding_key": entry.get("finding_key") or "",
             "entity_id": entry.get("entity_id") or "",
             "gone": entry.get("gone") is True,
             "severity": entry.get("severity"),
             "was": {k: v for k, v in _shape(entry).items() if k != "also"},
             "joined_at": int(now),
             **{k: entry.get(k) for k in ALSO_SAID}},
            *_also(entry.get("also"))]
    rows = [row for row in rows if row["text"]]
    if len(also) + len(rows) > MAX_ALSO:
        return False
    host["also"] = also + rows
    host.pop("clean", None)
    if not (host.get("quiet") and entry.get("quiet")):
        _unsettle_runs(host)        # the next pass says what it is about now
        return True
    known = _same_quiet(entry, host)
    for eid, family in entry["quiet"].items():
        at = (entry.get("back") or {}).get(eid)
        if eid not in known:
            host["quiet"] = {**host["quiet"], eid: family}
            for key in ("power", "must"):
                if eid in (entry.get(key) or {}):
                    host[key] = {**(host.get(key) or {}), eid: entry[key][eid]}
            if eid in (entry.get("reported") or ()):
                host["reported"] = [*(host.get("reported") or ()), eid]
        if at:
            host["back"] = {known.get(eid, eid): at, **(host.get("back") or {})}
    _mark_whole(host)
    return True


def _device_of_entry(entry: dict, device_of: dict | None,
                     items_of: dict | None = None) -> str:
    """The device a stored item is about: the one its entity is on now (a
    remote paired again is a new device in Home Assistant, and an item kept
    the old one), else its own `device`, else the one device every folded
    row's entity and everything its report listed (``items_of``, by finding
    key) is on."""
    device_of = device_of or {}
    own = str(device_of.get(str(entry.get("entity_id") or "")) or "")
    if own or entry.get("device"):
        return own or str(entry["device"])
    if entry.get("entity_id"):
        return ""
    found = {str(device_of.get(e) or "") for e in (
        *(a["entity_id"] for a in _also(entry.get("also")) if a.get("entity_id")),
        *((items_of or {}).get(entry.get("finding_key")) or ()))}
    found.discard("")
    return found.pop() if len(found) == 1 else ""


def _same_thing(entry: dict, device: str, entity_id: str,
                device_of: dict | None = None) -> bool:
    """Whether a stored item is about this device (or, with no device
    known on either side, this entity). A side that knows only its entity
    is resolved to its device through ``device_of`` first."""
    known = _device_of_entry(entry, device_of)
    if device and known:
        return known == str(device)
    return bool(entity_id) and str(entry.get("entity_id") or "") == str(entity_id)


@_mutates
def unmerge(item_id: int, finding_key: str) -> dict | None:
    """Take one folded report back out of an item — the Undo of a move
    that joined it (`add`'s `merged`), or of a move whose item `upkeep`
    later folded into another (then ``item_id`` is gone, and the open item
    holding ``finding_key`` is the one). Returns the item, or None."""
    items = _load()
    ids = {int(e.get("id") or 0) for e in items}
    for entry in items:
        if int(item_id) in ids:
            if int(entry.get("id") or 0) != int(item_id):
                continue
        elif not finding_key or not any(
                a.get("finding_key") == finding_key for a in entry.get("also") or []):
            continue
        also = _also(entry.get("also"))
        kept = [a for a in also if a["finding_key"] != finding_key]
        if len(kept) == len(also):
            return None
        if kept:
            entry["also"] = kept
        else:
            entry.pop("also", None)
        _write(items)
        return _shape(entry)
    return None


@_mutates
def split(item_id: int, finding_key: str,
          now: float | None = None) -> tuple[dict, dict] | None:
    """Give one joined report its own item again, as it was before: ``(that
    item, the one it was in)``, or None. The two are kept apart from then on."""
    items = _load()
    host = next((e for e in items if int(e.get("id") or 0) == int(item_id)
                 and e.get("status", "open") == "open"), None)
    rows = _also((host or {}).get("also"))
    row = next((r for r in rows if finding_key
                and r["finding_key"] == finding_key), None)
    if row is None or len([e for e in items
                           if e.get("status", "open") == "open"]) >= MAX_OPEN:
        return None
    taken = {int(e.get("id") or 0) for e in items}
    was = row.get("was") or {}
    entry = _shape({
        "origin": "finding", "status": "open", "device": host.get("device"),
        "added_at": int(time.time() if now is None else now),
        **was, **{k: v for k, v in row.items() if k not in ("was", "joined_at")},
        "id": was.get("id") if was.get("id") and was["id"] not in taken
        else _next_id(items, now)})
    entry.pop("clean", None)
    for eid, theirs in _same_quiet(entry, host).items():
        if theirs in (host.get("back") or {}):
            entry["back"] = {**(entry.get("back") or {}), eid: host["back"][theirs]}
    _mark_whole(entry)
    entry["apart"] = [*(entry.get("apart") or ()), host.get("finding_key") or ""]
    rest = [r for r in rows if r is not row]
    host.pop("also", None)
    if rest:
        host["also"] = rest
    host["apart"] = [*(host.get("apart") or ()), finding_key]
    host.pop("clean", None)
    items.append(entry)
    _write(items)
    return entry, _shape(host)


# What an item that outlived its date says when it is marked done by
# itself (`upkeep`).
PAST_NOTE = "The time it was about has passed."
# Producers whose rows are about one moment (`findings_store`'s
# `valid_until`), for an item moved here before the item kept that date:
# it is over once this long has gone by since it was added — the freeze
# check looks at most a night ahead. The near-freezing NIGHT is
# `climate.frost_ahead`'s row (`checks.thermal.FROST_CHECK`); 5.5.127 named
# only `climate.freeze`, which files no dated row, so a frost-night chore
# moved before items kept their date never lapsed (#2080).
DATED_SOURCES = frozenset({"check:climate.frost_ahead", "check:climate.freeze"})
DATED_LEGACY_S = 2 * 86400


@_mutates
def upkeep(now: float | None = None,
           device_of: dict | None = None,
           items_of: dict | None = None, about=None) -> dict:
    """The list's own housekeeping, from the scheduler's tick; writes only
    when something moved. Returns ``{"expired": [ids], "folded": [ids],
    "joined": [(the item folded, the item it is in)]}``.

    * An item from a report about a moment that is over (#1824: "Near
      freezing the night of …" a month later) is marked done, with
      `PAST_NOTE`: past its `valid_until`, or — an item moved before it
      kept one — from a `DATED_SOURCES` producer and `DATED_LEGACY_S` old.
      An item an older release folded other reports into before it lost
      its date gives up only its own report: the first folded one becomes
      the item, so an undated chore is never ticked off with a night.
    * Two open items from reports about one device (``device_of``:
      ``{entity id: device id}``, the panel's names map) are one: the newer
      is folded into the older as an `also` row, keeping its settled key.
      With no device known for either, two about one entity are one too
      (`add`'s `_same_thing`, which upkeep did not ask: #2080).
      Never an item with a date (#1988): it lapses on its own. An item
      kept without a device, from a report filed on no entity, is matched by
      the things that report listed (``items_of``, off the answers ledger).
      With ``about`` (`chore_devices.about`) an item about several devices
      takes in one about some of them, whichever is older, and never the
      other way round. One somebody took back out stays out (`split`).

    A person's own item (`origin` "hand") is never touched by either, and
    one somebody put back after its date closed it stays (`kept`)."""
    now = time.time() if now is None else float(now)
    device_of = device_of or {}
    items = _load()
    expired: list[int] = []
    changed = False
    for entry in items:
        if entry.get("status", "open") != "open" or entry.get("origin") != "finding":
            continue
        until = int(entry.get("valid_until") or 0)
        legacy = (not until and entry.get("source") in DATED_SOURCES
                  and now - int(entry.get("added_at") or now) >= DATED_LEGACY_S)
        if legacy and _also(entry.get("also")):
            first, *rest = _also(entry.get("also"))
            entry.update(text=first["text"], claim=first["claim"],
                         finding_key=first["finding_key"],
                         entity_id=first["entity_id"], source="",
                         source_title="", severity=first.get("severity"),
                         gone=first.get("gone") is True,
                         **{k: first.get(k, "") for k in ALSO_SAID})
            entry.pop("todo_line", None)
            entry.pop("from_case", None)
            if rest:
                entry["also"] = rest
            else:
                entry.pop("also", None)
            changed = True
        elif ((until and until <= now) or legacy) and not entry.get("kept"):
            _close(entry, "date", PAST_NOTE, now)
            expired.append(int(entry.get("id") or 0))
            changed = True
            continue
        dev = _device_of_entry(entry, device_of, items_of)
        if dev and dev != entry.get("device"):
            entry["device"] = dev
            changed = True
    joined: list[tuple[dict, dict]] = []
    hosts: list[tuple[str, dict]] = []
    out = []
    for entry in sorted(items, key=lambda e: (int(e.get("added_at") or 0),
                                              int(e.get("id") or 0))):
        dev = str(entry.get("device") or "")
        if not dev and entry.get("entity_id"):
            dev = "entity:" + str(entry["entity_id"])
        out.append(entry)
        if (entry.get("status", "open") != "open" or entry.get("origin") != "finding"
                or int(entry.get("valid_until") or 0)
                or not (dev or (about and about(entry)))):
            continue
        # A full item takes no more, so the newest that covers it is asked last.
        into = next((h for d, h in hosts if _covers(
            h, entry, about, bool(dev) and d == dev) and _fold_in(h, entry, now)), None)
        if into is not None:
            joined.append((_shape(entry), _shape(into)))
            out.remove(entry)
            continue
        for d, older in list(hosts):
            if _covers(entry, older, about, False) and _fold_in(entry, older, now):
                joined.append((_shape(older), _shape(entry)))
                hosts.remove((d, older))
                out.remove(older)
        hosts.append((dev, entry))
    folded = [one["id"] for one, _into in joined]
    changed = changed or bool(joined)
    if changed:
        order = {id(e): i for i, e in enumerate(items)}
        out.sort(key=lambda e: order[id(e)])
        _write(_pruned(out))
    return {"expired": expired, "folded": folded, "joined": joined}


def _pruned(items: list[dict]) -> list[dict]:
    """Keep every open item and the newest `MAX_DONE` finished ones."""
    open_items = [e for e in items if e.get("status", "open") != "done"]
    done = sorted([e for e in items if e.get("status") == "done"],
                  key=lambda e: -(int(e.get("done_at") or 0)))
    return open_items + done[:MAX_DONE]


@_mutates
def complete(item_id: int, note: str = "",
             now: float | None = None) -> dict | None:
    """Tick one off. Returns the item as it now is, or None if it is gone."""
    items = _load()
    found = None
    for entry in items:
        if int(entry.get("id") or 0) == int(item_id):
            if entry.get("status") == "done":
                return _shape(entry)
            entry["status"] = "done"
            entry["done_at"] = int(now if now is not None else time.time())
            entry["note"] = _clean(note, MAX_NOTE)
            found = _shape(entry)
            break
    if found is None:
        return None
    _write(_pruned(items))
    return found


def _close(entry: dict, by: str, note: str, now: float) -> None:
    entry.update(status="done", done_at=int(now), note=note, closed_by=by)
    _unsettle_runs(entry)


@_mutates
def note_clean(runs: dict[int, dict], closing: dict[int, str],
               reported: set[int] = frozenset(),
               now: float | None = None) -> list[dict]:
    """What a whole pass of the checks found about the open items it judged
    (`chore_clear`): ``runs`` is each one's run of clean passes as it now
    stands ({} for none), ``closing`` the note of each its check has found
    put right often enough, ``reported`` the ones it reports again, which
    ends the hold a person's Undo put on closing them (`kept`). Returns the
    items closed. Never a person's own.
    """
    now = time.time() if now is None else float(now)
    items = _load()
    closed = []
    for entry in items:
        item_id = int(entry.get("id") or 0)
        if (entry.get("status", "open") != "open"
                or entry.get("origin") != "finding"):
            continue
        if item_id in reported:
            entry.pop("kept", None)
        if item_id in closing:
            _close(entry, "check", closing[item_id], now)
            closed.append(_shape(entry))
        elif item_id in runs:
            entry["clean"] = runs[item_id]
    _write(_pruned(items))
    return closed


# What an item says when somebody cleared it because its device came back.
WORKING_NOTE = "It was working again."


@_mutates
def note_working(found: dict[int, dict], now: float | None = None) -> None:
    """What a whole pass of the checks found of the devices open items said
    were quiet (`chore_clear._Pass.working`): ``{item id: {"quiet": {entity:
    its device's entities}, "back": {entity: (since when it works, whether
    that is steady)}}}`` (`chore_devices.works`), 0 for one that does not and
    None for one the pass could not tell about, which leaves what was found
    before. ``power``, ``must`` and ``reported`` are kept for the look between passes. Marked and never closed on this: a dying
    battery comes back for a minute. Never a person's own."""
    now = time.time() if now is None else float(now)
    _mark(lambda entry: found.get(int(entry.get("id") or 0)), now)


@_mutates
def look_again(look) -> bool:
    """The same between two passes, from what the event bus has heard since:
    ``look(item)`` is `chore_devices.look`. Whether anything moved."""
    return _mark(lambda entry: {"back": look(entry) or {}}
                 if entry.get("quiet") else None, None)


def _mark(asked, now: float | None) -> bool:
    """One that works, and is not steady yet, waits in ``heard`` from the first
    look that found it so. It is marked once `chore_devices.STEADY_S` of looks
    have found it reading, and any that does not starts it over."""
    import chore_devices  # noqa: PLC0415 — it reads the checks
    items, changed, at_now = _load(), False, time.time() if now is None else now
    for entry in items:
        row = asked(entry) if (entry.get("status", "open") == "open"
                               and entry.get("origin") == "finding") else None
        if row is None:
            continue
        before = {k: entry.get(k) for k in ("quiet", "back", "working_since", "heard")}
        quiet = row["quiet"] if "quiet" in row else entry.get("quiet") or {}
        # The first time found stands until it goes quiet.
        back = {e: at for e, at in (entry.get("back") or {}).items() if e in quiet}
        heard = {e: at for e, at in (entry.get("heard") or {}).items() if e in quiet}
        for eid, found in row["back"].items():
            if found is None or eid not in quiet:
                continue
            at, steady = found
            if not at:
                back.pop(eid, None)
                heard.pop(eid, None)
            elif eid not in back:
                first = heard.setdefault(eid, int(at_now))
                if steady or at_now - first >= chore_devices.STEADY_S:
                    back[eid] = int(at)
                    heard.pop(eid)
        kept = [(k, row[k]) for k in ("power", "must", "reported") if k in row]
        for key, value in (("quiet", quiet), ("back", back), ("heard", heard), *kept):
            if value:
                entry[key] = value
            else:
                entry.pop(key, None)
        _mark_whole(entry)
        if {k: entry.get(k) for k in before} != before:
            changed = True
        if now is not None and quiet:
            entry["quiet_at"] = int(now)
            changed = True
    if changed:
        _write(items)
    return changed


@_mutates
def reopen(item_id: int) -> dict | None:
    """Put a finished item back — the toast's Undo, and History's.

    One that closed itself is `kept` from then on: the reading that closed
    it still stands, and would only close it again (`came_back` lifts it).
    """
    items = _load()
    found = None
    for entry in items:
        if int(entry.get("id") or 0) == int(item_id):
            if entry.pop("closed_by", None):
                entry["kept"] = int(time.time())
            entry.pop("clean", None)
            entry["status"] = "open"
            entry["done_at"] = 0
            entry["note"] = ""
            found = _shape(entry)
            break
    if found is None:
        return None
    _write(items)
    return found


# A chore that came from a house check is ticked off on somebody's word,
# and the check that filed it is the one reading that can say whether it
# is done: a ZSE44 still at 0% twelve days after "Done", an integration
# still in setup_retry. So a check that RAN and still reports the problem,
# past this long after the tick, puts the chore back on the list saying
# so. Long enough that a sleepy battery device has reported its new level
# and a reloaded integration has finished setting up; a check that did not
# run reopens nothing, `clear_resolved`'s rule.
CHORE_SETTLE_S = 2 * 3600
# Checks that can see a chore happen and cannot see it done. A printer's
# status says "finish" until the next job starts, whatever was taken off
# the bed, so re-running `chore.job_done` after the tick reports exactly
# what it reported before it — and putting the chore back "because the
# check still reports it" would be the check contradicting a person about
# the one fact it has no way to read. Their chores end on the press.
UNSEEN_DONE_SOURCES = frozenset({"check:chore.job_done"})
CAME_BACK_NOTE = ("Came back: the check that reported this still reports it "
                  "after you marked it done.")


def still_reported(sources: set[str], keep_keys: set[str],
                   now: float | None = None) -> list[dict]:
    """Done chores from a check in ``sources`` whose key that pass still
    reported, past `CHORE_SETTLE_S`. A read: nothing is written. Never one
    the check itself closed: that one's report is a new one
    (`chore_clear.back_again`)."""
    now = time.time() if now is None else float(now)
    out = []
    for entry in _load():
        item = _shape(entry)
        if (item["status"] == "done" and item["origin"] == "finding"
                and item["source"].startswith("check:")
                and item["source"] in sources
                and item["source"] not in UNSEEN_DONE_SOURCES
                and item.get("closed_by") != "check"
                and item["finding_key"] in keep_keys
                and item["done_at"]
                and now - item["done_at"] >= CHORE_SETTLE_S):
            out.append(item)
    return out


@_mutates
def came_back(item_ids: list[int], now: float | None = None,
              note: str = CAME_BACK_NOTE) -> list[dict]:
    """Put finished chores back on the list because they are not done.

    Not `reopen` (the toast's Undo, which clears the note): this one says
    why, and stamps `came_back`, so the item reads as the check speaking
    rather than as somebody's mis-tap. Returns the items reopened.
    """
    now = time.time() if now is None else float(now)
    wanted = {int(i) for i in item_ids}
    items = _load()
    out = []
    for entry in items:
        if (int(entry.get("id") or 0) in wanted
                and entry.get("status") == "done"):
            entry["status"] = "open"
            entry["done_at"] = 0
            entry["came_back"] = int(now)
            entry["note"] = note
            for key in ("closed_by", "clean", "kept"):
                entry.pop(key, None)
            out.append(_shape(entry))
    if out:
        _write(items)
    return out


@_mutates
def restore(item: dict) -> dict | None:
    """Put a removed item back under its own id — the Undo for a drop.

    Refused over an occupied id, `findings_store.restore`'s rule: if
    something else has taken it, the list holds something newer and
    putting this back would throw that away.
    """
    shaped = _shape(item)
    if not shaped["text"] or not shaped["id"]:
        return None
    items = _load()
    if any(int(e.get("id") or 0) == shaped["id"] for e in items):
        return None
    items.append(shaped)
    _write(_pruned(items))
    return shaped


@_mutates
def remove(item_id: int) -> dict | None:
    """Take one off the list entirely. Returns what was removed."""
    items = _load()
    removed = None
    kept = []
    for entry in items:
        if removed is None and int(entry.get("id") or 0) == int(item_id):
            removed = _shape(entry)
            continue
        kept.append(entry)
    if removed is None:
        return None
    _write(kept)
    return removed


# ---------------------------------------------------------------------------
# The mirror
# ---------------------------------------------------------------------------

# Which open items are asleep: `{case id: epoch}` off the cases' snooze
# sidecar (`t:<id>`), handed in by the panel at import because `cases`
# reads this store and so this store may not import it. Snooze on a To Do
# row hides it on the panel until it lapses; the mirror has to hide it too,
# or the To-do app lists chores the section it copies does not.
SNOOZED = None

_LAST_PUBLISHED: str | None = None


def _asleep(now: float) -> dict[int, int]:
    """`{item id: until}` for the items whose snooze has not lapsed. A
    sidecar that cannot be read hides nothing — `cases._read_snoozes`'
    direction, one extra row rather than a hidden one."""
    if SNOOZED is None:
        return {}
    try:
        rows = SNOOZED() or {}
    except Exception as exc:  # noqa: BLE001 — never hide a chore over a read
        log.debug("could not read the to-do snoozes: %s", exc)
        return {}
    out: dict[int, int] = {}
    for key, until in rows.items():
        if not str(key).startswith("t:"):
            continue
        try:
            item_id, until = int(str(key)[2:]), int(until)
        except (TypeError, ValueError):
            continue
        if until > now:
            out[item_id] = until
    return out


def shown(now: float | None = None) -> dict:
    """What the panel's To Do section lists: the open items that are not
    snoozed, and how many are asleep. The mirror, `todo.brain` and the To
    Do count read this, so the three are one number."""
    now = time.time() if now is None else now
    listed = listing()
    asleep = _asleep(now)
    items = [i for i in listed["items"] if int(i.get("id") or 0) not in asleep]
    return {"items": items, "open": len(items),
            "snoozed": len(listed["items"]) - len(items),
            "next_wake": min(asleep.values()) if asleep else None}


# What an item's headline and line are (`findings_store.todo_item_parts`),
# set by the server; the stored text and no line when it is not set or fails.
WORDS = None


def _headlined(item: dict, assistant: str) -> dict:
    """An item as the mirror lists it: the headline, the one line and the
    source the panel's card shows, so the phone's To-do list and the panel
    say the same thing, and the description never repeats the whole fix
    (#879)."""
    import known_from  # noqa: PLC0415 — it reads the findings store
    import older_words  # noqa: PLC0415 — and so does this
    item = older_words.todo(item)
    hook = WORDS
    try:
        text, line = hook(item) if hook is not None else ("", "")
    except Exception:  # noqa: BLE001 — the stored text stands in
        text, line = "", ""
    item = {**{k: v for k, v in item.items()
               if k not in ("quiet", "quiet_at", "back", "apart", "things")},
            **({"also": [{k: v for k, v in row.items() if k != "was"}
                         for row in item["also"]]} if item.get("also") else {}),
            "text": text or item.get("text") or "", "line": line or "",
            **({"severity": "info"} if item.get("working_since") else {}),
            "source_name": known_from.of(item, assistant)}
    # A chore from a report is brAIn's words, under the name that signs it; one
    # somebody typed is theirs.
    return item if item.get("origin") != "finding" else personality.spoken(
        item, ("text", "headline", "line", "claim", "detail", "fix"), assistant)


def publish_state(only_if_changed: bool = False) -> bool:
    """Republish the shared-volume copy the integration reads.

    Skipped where the shared volume's parent does not exist, so a dev
    checkout does not grow a stray `/config`; an OSError is a warning and
    never a lost item, because the item is already safe in `/data` before
    this is reached. The findings mirror's rules, for its reasons.

    It lists what the panel's To Do lists — open and not snoozed. A snooze
    starts and lapses without this store being written, so the scheduler
    calls it every tick with `only_if_changed`, which writes only when
    what it would say moved. Answers whether it wrote.
    """
    global _LAST_PUBLISHED
    if not STATE_FILE.parent.parent.exists():
        return False
    try:
        view = shown()
        assistant = personality.assistant_name()
        body = {"open": view["open"], "snoozed": view["snoozed"],
                "items": [_headlined(i, assistant) for i in view["items"]]}
        digest = json.dumps(body, sort_keys=True, default=str)
        if (only_if_changed and digest == _LAST_PUBLISHED
                and STATE_FILE.exists()):
            return False
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(STATE_FILE, {
            "generated_at": int(time.time()), **body})
        _LAST_PUBLISHED = digest
        return True
    except OSError as exc:
        log.warning("could not publish the to-do mirror: %s", exc)
        return False
