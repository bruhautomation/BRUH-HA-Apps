"""What the states were when brAIn last looked at a finding, and whether they
have moved since.

A look costs a model run and its verdict is about a moment. A row whose
states read exactly as they did at that moment has nothing new for a second
look, however its check words the detail this pass; a row one of whose
states moved has. Two things read it:

  * a row on the list keeps its verdict through a reworded detail
    (`findings_store._verdict_outdated`), and a second row from the same
    check about the same entity in the same words waits behind the card
    that was judged (`twin`);
  * a row a look set aside, taken off when its check missed it for a pass
    and then filed again unchanged, is set aside again with that verdict
    (`remember`, `inherit`) rather than shown or sent as new.

Quiet is the exception here, never the default. A verdict passes to another
row only for a check whose fault is the entity's own state
(`STATE_IS_FAULT`): an automation reads "on" whether or not it failed again.
A state nobody read, a state that moved, a worse severity, a report that
grew or is about another step or port (`grew`, by `report_figures`), or
anything about safety, a door, water or food goes to a look as it always
did. Nothing here raises.
"""
from __future__ import annotations

import logging
import re
import time

import atomic_write
import began
import report_figures
import wrong_premise

log = logging.getLogger("brain.same_look")

MAX_STATES = 400
MAX_KEPT = 200
MAX_JUDGED = 6
KEPT_S = 14 * 86400
# The checks about what something reads. Their detail may also word the state
# of a neighbour (a door's lock), and that alone moving is not a new report.
STATE_CHECKS = ("check:dev.", "check:base.")
_NEIGHBOUR_WORDS = frozenset({"locked", "unlocked", "locking", "unlocking",
                              "open", "opened", "closed", "shut"})
# The checks whose fault IS the entity's state, so the same state since the
# same moment is the same occurrence. Nothing else inherits a verdict: an
# automation reads "on" whether or not it failed again, and a quiet Zigbee
# sensor keeps its last value through every silence.
_DOWN = frozenset({"check:dev.unavailable", "check:dev.restored"})
STATE_IS_FAULT = _DOWN | {"check:dev.frozen", "check:dev.implausible",
                          "check:base.unusual"}
BEHIND = ("This is already on your list, and nothing about it has changed "
          "since brAIn looked at it.")
# Water and heat a household would want to hear of under any name.
_WET_RE = re.compile(r"sump|flood|leak|boiler|furnace|cistern|water|well[ _]?pump", re.I)
_NUMBER_RE = re.compile(r"^\s*-?\d+(?:[.,]\d+)?\s*$")


def _store():
    import findings_store  # noqa: PLC0415 - it imports this module
    return findings_store


def _named(obj: dict) -> list[str]:
    """Every thing a report names, before the store's caps cut its lists."""
    named = [obj.get("entity_id"), *(obj.get("items") or [])]
    named += [ev.get("entity") for ev in obj.get("evidence") or []
              if isinstance(ev, dict)]
    return [n for n in dict.fromkeys(str(n or "") for n in named)
            if n][:MAX_STATES]


def report(entry: dict, obj: dict) -> None:
    """Keep on a row what its rule reports now, in the rule's own words: a
    look may have rewritten the detail, and the stored lists are capped."""
    entry["reported"] = {"detail": str(obj.get("detail") or ""),
                         "named": _named(obj)}
    if obj.get("began"):
        entry["reported"]["began"] = began.clean(obj["began"])
    if obj.get("_passed_record"):
        entry["reported"]["passed_record"] = True


def measured(entry: dict) -> dict:
    """What a row's check measured that its look is told and held to: when it
    began (`began`), and that the row passed the test its rule's own record
    sets (`rule_record.settle_look`)."""
    said = entry.get("reported")
    said = said if isinstance(said, dict) else {}
    return {"began": began.clean(said.get("began")),
            "passed_record": said.get("passed_record") is True}


def _involved(entry: dict) -> list[str]:
    named = dict.fromkeys([*_named(entry),
                           *((entry.get("reported") or {}).get("named") or [])])
    return [e for e in named if "." in e][:MAX_STATES]


def states(entry: dict) -> dict[str, list[str]]:
    """``{entity id: [state, since]}`` for what a row is about, or ``{}``
    when its own subject has no known state: not known is not the same.
    A figure that is only evidence moves all day and is left out."""
    live, out = _store().LIVE_STATES, {}
    subject = str(entry.get("entity_id") or "")
    for eid in _involved(entry):
        row = live.get(eid)
        state = str(row.get("state") or "") if isinstance(row, dict) else ""
        if not state:
            if eid == subject:
                return {}
            continue
        if eid != subject and _NUMBER_RE.match(state):
            continue
        out[eid] = [state, str(row.get("last_changed") or "")]
    return out if subject in out else {}


def stamp(entry: dict, when: float) -> None:
    """Put on a row the states the verdict just written was given over. One
    that moved while the look was running was not what it saw, so nothing is
    recorded and the next report is looked at."""
    if (entry.get("triage") or {}).get("verdict") not in ("held", "elevated"):
        return
    said = entry.get("reported")
    if isinstance(said, dict):
        before = (entry.get("judged") or {}).get("details") or []
        detail = said.get("detail") or ""
        entry["judged"] = {
            "named": list(said.get("named") or []),
            "details": [*(d for d in before if d != detail), detail][-MAX_JUDGED:]}
    now = states(entry)
    changed = _store()._changed_at
    if any(changed(since) > float(when) for _s, since in now.values()):
        now = {}
    entry["looked_states"] = now


def unmoved(entry: dict) -> bool:
    """Whether every state the last look saw reads as it did then."""
    seen = entry.get("looked_states")
    return bool(isinstance(seen, dict) and seen and states(entry) == seen)


def _words(detail) -> set[str]:
    import answer_ends  # noqa: PLC0415 - a leaf of the store
    store = _store()
    return store._named_words(answer_ends.without_when(
        store._OWNER_CITE_RE.sub("", str(detail or ""))))


def grew(entry: dict, obj: dict) -> bool:
    """Whether a check's report names something the look on this row did not
    see, counts more, reads far worse, or is about another step or port. A
    row judged before this was kept is measured from what it says now."""
    if (entry.get("triage") or {}).get("verdict") not in ("held", "elevated"):
        return False
    seen = entry.get("judged")
    if not isinstance(seen, dict) or not seen.get("details"):
        said = entry.get("reported") or {
            "detail": str(entry.get("detail") or ""), "named": _named(entry)}
        entry["judged"] = seen = {"named": list(said.get("named") or []),
                                  "details": [said.get("detail") or ""]}
    detail = str(obj.get("detail") or "")
    return (bool(set(_named(obj)) - set(seen.get("named") or []))
            or not report_figures.same_things(seen["details"][-1], detail)
            or report_figures.worse(seen["details"], detail))


def still_judged(entry: dict, obj: dict) -> bool:
    """Whether a check's reworded row keeps the verdict it has: a check about
    states, none of them moved, and nothing in the words but how a neighbour
    reads. A row that was set aside and that safety covers is looked at again
    whatever the states say."""
    import settled_normal  # noqa: PLC0415 - it imports this module
    if entry.get("status") == "held" and settled_normal.covers(entry, obj):
        return True
    seen = (entry.get("judged") or {}).get("details") or []
    if (not seen or not str(entry.get("source") or "").startswith(STATE_CHECKS)
            or not unmoved(entry)
            or (entry.get("status") == "held" and floor(entry))):
        return False
    return _words(seen[-1]) ^ _words(obj.get("detail")) <= _NEIGHBOUR_WORDS


def its_state_is_the_fault(entry: dict) -> bool:
    """Whether the same state since the same moment is the same occurrence:
    one of `STATE_IS_FAULT`, on an entity whose state has a known start."""
    source = str(entry.get("source") or "")
    row = _store().LIVE_STATES.get(str(entry.get("entity_id") or ""))
    if source not in STATE_IS_FAULT or not isinstance(row, dict):
        return False
    return (_store()._changed_at(row.get("last_changed")) > 0
            and (source not in _DOWN
                 or str(row.get("state")) in ("unavailable", "unknown")))


def floor(entry: dict) -> str:
    """Why this row may not be set aside without a look of its own, or ""."""
    import corrections  # noqa: PLC0415 - it imports the stores
    import resident  # noqa: PLC0415 - it reads the store's vocabulary
    store = _store()
    eid = str(entry.get("entity_id") or "")
    named = store._names_now().get(eid)
    named = named if isinstance(named, dict) else {}
    if str(entry.get("severity") or "") in ("serious", "critical"):
        return "it is serious"
    if _WET_RE.search(f"{eid} {named.get('name') or ''}"):
        return "it is about water or heat"
    return (store.not_news_floor(entry)
            or corrections.record_floor(
                eid, device_class=str(named.get("class") or ""),
                name=f"{named.get('name') or ''} {entry.get('text') or ''}")
            or resident.never_ignore({"kind": "check",
                                      "source": entry.get("source")})[1])


def twin(entry: dict, items: list[dict], obj: dict) -> dict | None:
    """The card on the list that a look already judged and that ``entry`` is
    again: the same check, entity and words (figures apart), the same states
    as at that look. None for anything safety covers."""
    source, eid = str(entry.get("source") or ""), str(entry.get("entity_id") or "")
    if not eid or not its_state_is_the_fault(entry) or floor(entry):
        return None
    import decision_trail  # noqa: PLC0415 - a leaf, read lazily
    # Only a running figure ("for 3 days") may differ: "port 2" is another
    # port, and another fault.
    words = decision_trail._cause(entry.get("text"))
    for card in items:
        if (card.get("status") == "open" and card is not entry
                and card.get("ts") != entry.get("ts")
                and card.get("source") == source
                and card.get("entity_id") == eid
                and (card.get("triage") or {}).get("verdict")
                in ("held", "elevated")
                and decision_trail._cause(card.get("text")) == words
                and not _worse(entry, card) and unmoved(card)
                and not grew(card, obj)):
            return card
    return None


def _worse(entry: dict, than: dict) -> bool:
    rank = _store()._severity_rank
    return rank(entry.get("severity")) > rank(than.get("severity"))


# ---------------------------------------------------------------------------
# What a look set aside, kept past the row
# ---------------------------------------------------------------------------


def _file():
    return _store().FINDINGS_FILE.with_name("held_looks.json")


def _read() -> list[dict]:
    try:
        raw = atomic_write.read_json(_file())
    except (OSError, ValueError):
        return []
    rows = raw.get("held") if isinstance(raw, dict) else None
    return [r for r in rows or [] if isinstance(r, dict)]


def _key(entry: dict) -> tuple[str, str, str]:
    return (str(entry.get("source") or ""), str(entry.get("entity_id") or ""),
            _store().normalize(entry.get("text") or ""))


def remember(gone: list[dict], items: list[dict],
             now: float | None = None) -> int:
    """Keep the verdicts on the rows a pass is taking off (``gone``, read in
    full from ``items``) that a look had set aside. Never one held by brAIn's
    record of answers, and never one a person had put back."""
    now = time.time() if now is None else float(now)
    left = {int(g.get("ts") or 0) for g in gone if g.get("status") == "held"}
    if not left:
        return 0
    keep = []
    for row in items:
        said = row.get("triage") if isinstance(row.get("triage"), dict) else {}
        if (int(row.get("ts") or 0) in left and row.get("looked_states")
                and row.get("entity_id")
                and str(row.get("source") or "") in STATE_IS_FAULT
                and (row.get("judged") or {}).get("details")
                and said.get("verdict") == "held" and not said.get("by_record")
                and not said.get("elevated_by_person") and not floor(row)):
            keep.append({k: row.get(k) for k in (
                "source", "entity_id", "text", "detail", "severity",
                "looked_states", "judged", "triage", "premise")} | {"kept_at": int(now)})
    if keep:
        new = {_key(r) for r in keep}
        old = [r for r in _read() if _key(r) not in new
               and now - float(r.get("kept_at") or 0) < KEPT_S]
        try:
            atomic_write.write_json(_file(), {"held": (old + keep)[-MAX_KEPT:]})
        except OSError as exc:
            log.debug("could not keep a look's verdict: %s", exc)
            return 0
    return len(keep)


def _same_start(row: dict, entry: dict) -> bool:
    """The same states since the same moment. A restart of Home Assistant
    gives every state a new moment; the check's own words for when it began,
    unchanged, say it is the same one."""
    now, was = states(entry), row.get("looked_states") or {}
    if not now or {e: s[0] for e, s in now.items()} != {
            e: s[0] for e, s in was.items()}:
        return False
    if now == was:
        return True
    import answer_ends  # noqa: PLC0415 - a leaf of the store
    detail = str(entry.get("detail") or "")
    return bool(detail and detail == row["judged"]["details"][-1]
                and answer_ends.without_when(detail).strip() != detail.strip())


def settle(entry: dict, items: list[dict], obj: dict, *,
           say: bool = True) -> bool:
    """Set a row being filed aside when a look has already answered it: it is
    the card on the list again (`twin`), or a report a look set aside
    (`inherit`). False leaves the row as it was filed."""
    if str(entry.get("source") or "").startswith("check:"):
        report(entry, obj)
    try:
        card = twin(entry, items, obj)
    except Exception as exc:  # noqa: BLE001 - a look is the safe answer
        log.warning("could not compare a report with the list: %s", exc)
        card = None
    if card is None:
        import settled_normal  # noqa: PLC0415 - it imports this module
        return (inherit(entry, obj, say=say)
                or settled_normal.settle(entry, obj, say=say))
    seen = card.get("triage") or {}
    entry["status"] = "held"
    entry["triage"] = _store()._clean_triage({
        "verdict": "held", "reason": BEHIND, "at": seen.get("at"),
        "v": seen.get("v"), "behind": card.get("ts")})
    entry["looked_states"] = states(entry)
    entry["judged"] = dict(card.get("judged") or {})
    entry.pop("triaging_since", None)
    if say:
        note("look_same", entry, BEHIND)
    return True


def inherit(entry: dict, obj: dict, now: float | None = None, *,
            say: bool = True) -> bool:
    """Set a new row aside with the verdict a look gave the same report, and
    say so on the decision trail."""
    try:
        if not its_state_is_the_fault(entry) or floor(entry):
            return False
        now = time.time() if now is None else float(now)
        store, key = _store(), _key(entry)
        row = next((r for r in _read() if _key(r) == key
                    and now - float(r.get("kept_at") or 0) < KEPT_S), None)
        if (row is None or _worse(entry, row) or not _same_start(row, entry)
                or not row.get("judged") or grew(row, obj)
                or _words(row["judged"]["details"][-1])
                != _words(obj.get("detail"))):
            return False
        said = store._clean_triage(row.get("triage"))
        if said.get("verdict") != "held":
            return False
    except Exception as exc:  # noqa: BLE001 - a look is the safe answer
        log.warning("could not read an earlier look's verdict: %s", exc)
        return False
    entry["status"] = "held"
    entry["triage"] = said
    entry["looked_states"] = states(entry)
    entry["judged"] = dict(row["judged"])
    if row.get("premise"):
        wrong_premise.set_aside(entry)
    entry.pop("triaging_since", None)
    if say:
        note("look_same", entry, said.get("reason") or "")
    return True


def put_back(entry: dict) -> None:
    """A person put a row a look set aside back on the list."""
    import settled_normal  # noqa: PLC0415 - it imports this module
    settled_normal.forget(entry)


def note(kind: str, entry: dict, reason: str) -> None:
    try:
        import decision_trail  # noqa: PLC0415 - a leaf, read lazily
        decision_trail.note_many([{
            "kind": kind, "subject": str(entry.get("entity_id") or ""),
            "check": str(entry.get("source") or "").removeprefix("check:"),
            "reason": reason, "text": str(entry.get("text") or "")}])
    except Exception as exc:  # noqa: BLE001 - the trail never costs a move
        log.debug("could not note %s: %s", kind, exc)
