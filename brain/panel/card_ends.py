"""What ends a card by itself: the state its `clears_when` names, and those of
the reports that joined it. The rows are `findings_store`'s; this decides
whether one is over and says it in words. Never a house check, somebody's own
words, or anything on the safety lane. And what a card's end does to the rows
held because it already said the same (`_free_followers`).
"""
from __future__ import annotations

import findings_store

# The producers whose rows a named state never ends: a house check re-runs
# its own rule, a correction is somebody's own words, and a safety-lane row
# is never hidden on a state a model named.
NO_SELF_END = frozenset({"correction", "safety"})


# The device classes a named state never ends a row about: a smoke, gas,
# CO or leak detector going quiet is not the danger over
# (`episodes.SAFETY_CLASSES`, which holds `signals.HOT_SAFETY_CLASSES`).
SAFETY_END_CLASSES = frozenset({
    "smoke", "gas", "carbon_monoxide", "moisture", "safety", "problem",
    "tamper", "heat", "cold"})


def may_end_itself(entry: dict) -> bool:
    """Whether a row may end on the state its `clears_when` names: never a
    house check (it re-runs its own rule), a correction, a safety-lane row,
    a row flagged as safety, or a row whose entity or ending entity is a
    safety device by its class (`findings_store._names_now`)."""
    if not isinstance(entry, dict):
        return False
    source = str(entry.get("source") or "")
    if source.startswith("check:") or source in NO_SELF_END:
        return False
    if entry.get("safety") is True:
        return False
    import device_fault  # noqa: PLC0415 - it imports the store
    # A device's own fault is over when the entity that reports it says so.
    never = SAFETY_END_CLASSES - ({"problem"} if device_fault.lasts(entry)
                                  else set())
    names = findings_store._names_now()
    for eid in (entry.get("entity_id"),
                *(end.get("entity_id") for end in _endings(entry))):
        named = names.get(str(eid or ""))
        if isinstance(named, dict) and str(
                named.get("class") or "") in never:
            return False
    return True


def _endings(entry: dict) -> list[dict]:
    """Every state that has to be read before a row is over: its own, and
    those of the reports that joined it (`card_joins._join`). [] when it names none."""
    end = entry.get("clears_when")
    if not isinstance(end, dict):
        return []
    also = entry.get("clears_also")
    return [end, *(e for e in (also if isinstance(also, list) else [])
                   if isinstance(e, dict))]


def _ending_words(end: dict) -> str:
    """"Back door reads closed": one ending as the entity's own card says
    it — a door contact's `off` is "closed" (`episodes.EVENT_WORDS`, by
    device class)."""
    import episodes  # noqa: PLC0415 — panel-local, imports no store
    from checks._util import state_words  # noqa: PLC0415
    eid, state = str(end["entity_id"]), str(end["state"])
    named = findings_store._names_now().get(eid)
    named = named if isinstance(named, dict) else {}
    said = state_words(state)
    if state == "no_fault":
        return f"{named.get('name') or eid} reports no fault"
    if eid.startswith("binary_sensor.") and state in ("on", "off"):
        pair = episodes.EVENT_WORDS.get(str(named.get("class") or ""))
        if pair:
            said = pair[0 if state == "on" else 1]
    return f"{named.get('name') or eid} reads {said}"


def with_ending(text: str, before: list[dict], after: list[dict]) -> str:
    """``text`` with the sentence saying what ends the card (#2048)
    changed from the ``before`` endings to the ``after`` ones; taken out
    when none are left, and only ever where it was (or, with no
    ``before``, at the end)."""
    def line(ends: list[dict]) -> str:
        return ("brAIn will clear this when "
                + " and ".join(_ending_words(e) for e in ends) + "."
                if ends else "")
    old, new, text = line(before), line(after), str(text or "").strip()
    if old:
        return " ".join(text.replace(old, new).split()) if old in text \
            else text
    if text and new and not text.endswith((".", "!", "?")):
        text += "."
    return f"{text} {new}".strip()


def reached_its_end(entry: dict, states: dict | None = None) -> bool:
    """Whether a row's `clears_when` entity reads the state that ends it
    (#2048), and every other report on it has ended too (`_endings`).
    Only a row a look wrote it on (never a house check, which
    re-runs its own rule, never somebody's own words, never a safety-lane
    row: `NO_SELF_END`), and only off a
    state the panel actually heard: an entity not heard from proves
    nothing."""
    states = findings_store.LIVE_STATES if states is None else states
    if not isinstance(entry, dict) or not isinstance(states, dict):
        return False
    ends = _endings(entry)
    if not ends or not may_end_itself(entry):
        return False

    import device_fault  # noqa: PLC0415 - it imports the store

    def over(end: dict) -> bool:
        live = states.get(str(end.get("entity_id") or ""))
        if end.get("state") == device_fault.NO_FAULT:
            return device_fault.cleared(str(end.get("entity_id") or ""), live)
        return (isinstance(live, dict) and bool(end.get("state"))
                and str(live.get("state") or "") == str(end["state"]))
    return all(over(end) for end in ends)


def ends_on(entity_id: str) -> bool:
    """Whether an open row names ``entity_id`` as what ends it — the bus's
    cheap question before it asks the store to sweep (`clear_returned`)."""
    return str(entity_id or "") in _ENDS_ON


# The entities open rows end on (`clears_when`), kept with every write so
# the bus can ask without reading the file.
_ENDS_ON: set[str] = set()


def _note_ends(items: list[dict]) -> None:
    _ENDS_ON.clear()
    for entry in items:
        if entry.get("status") in findings_store.RETURN_CLEARS and may_end_itself(entry):
            _ENDS_ON.update(str(end.get("entity_id") or "")
                            for end in _endings(entry))


# A card still in the store under one of these is no longer in front of
# anybody. Gone from the store is the usual end.
_OVER = ("ignored", "held")


def _free_followers(items: list[dict]) -> None:
    """Send every row held behind a card that has ended back to a look.

    "The boiler card already says this" was the whole reason it was held,
    so with that card gone nothing has judged the row by itself. A look
    does, as for any new row: it is never put on the list from here. Asked
    on every write, which is the one place every ending passes through."""
    live = {int(f.get("ts") or 0) for f in items if f.get("status") not in _OVER}
    for entry in items:
        record = entry.get("triage")
        if (entry.get("status") != "held" or not isinstance(record, dict)
                or not record.get("behind") or int(record["behind"]) in live):
            continue
        entry["triage"] = {k: v for k, v in record.items() if k != "behind"}
        findings_store._send_to_look(entry)
