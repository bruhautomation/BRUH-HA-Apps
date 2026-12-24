"""Two reports on one event are one card: when a report is the other half of a
card that is already open, and how its words, evidence and ending go on it.
"""
from __future__ import annotations

import time

from answers import clean_fault
import card_ends
import findings_store
import textclip

# One event, looked into twice: the back door opens, the look at its lock
# says it was left unlocked and the look at its contact says it was left
# open, and the household got two cards minutes apart. The second joins the
# first instead (`add_case`, the Resident's own rows only): filed within
# `JOIN_WINDOW_S`, the same kind of fault, about the same door (the lock, its
# own door sensor and that door's contact, `server._note_registry`) or the
# same device. Nothing it says is lost: its claim is on the card
# (`joined`, `{entity: claim}`), later reports about it go there too, and the
# card ends only when both have ended.
JOIN_WINDOW_S = 3600
# Two numbers on one device are two things (its two probes, its battery and
# its temperature), so a reading never joins.
NEVER_JOINS = frozenset({"reading"})


def _joins(items: list[dict], entry: dict) -> dict | None:
    """The open card this report is the other half of, or None. Never one
    less serious than the report: joining sends no message, so the worse
    half would go unsaid. Nor a snoozed one, which nobody sees, unless this
    half was already on it when it was put away. Off its door, never
    anything on the safety lane or that lets water through: each lock, leak
    and valve keeps its own card."""
    fault, eid = clean_fault(entry.get("fault")), str(entry["entity_id"])
    if (str(entry.get("source") or "") != findings_store.RESIDENT_SOURCE or not eid
            or entry.get("kind") != "problem" or not fault
            or fault in NEVER_JOINS):
        return None
    import budget_lane  # noqa: PLC0415 — panel-local, imports no store
    names = findings_store._names_now()

    def known(e: str) -> dict:
        return names.get(e) if isinstance(names.get(e), dict) else {}

    def alone(e: str) -> bool:
        row = known(e)
        return (budget_lane.on_safety_lane(e, str(row.get("class") or ""))
                or budget_lane.moves_water(e, str(row.get("platform") or "")))

    def together(other: str) -> bool:
        door = known(eid).get("door")
        if door and door == known(other).get("door"):
            return True
        return bool(findings_store._device_of(eid) and findings_store._device_of(eid) == findings_store._device_of(other)
                    and not alone(eid) and not alone(other))

    now = time.time()
    for host in items:
        other = str(host.get("entity_id") or "")
        if (host.get("status") in ("open", "needs_you")
                and str(host.get("source") or "") == findings_store.RESIDENT_SOURCE
                and host.get("kind") == "problem" and other and other != eid
                and clean_fault(host.get("fault")) == fault
                and findings_store._severity_rank(host.get("severity"))
                >= findings_store._severity_rank(entry.get("severity"))
                and (eid in (host.get("joined") or {})
                     or (not findings_store.is_snoozed(host, now)
                         and 0 <= now - float(host.get("ts") or 0)
                         <= JOIN_WINDOW_S and together(other)))):
            return host
    return None


def _with_joined(detail: str, claims) -> str:
    """A card's own detail, then the claim of each report that joined it."""
    said = " ".join(claims)
    return " ".join(p for p in (textclip.shorten(
        str(detail or "").strip(), findings_store.MAX_DETAIL - len(said) - 1), said) if p)


def _join(host: dict, entry: dict) -> None:
    """Put a report on the card it is the other half of (`_joins`): its
    claim at the end of the detail, its evidence beside the card's, and the
    card over only when both are. A half that names no ending of its own
    leaves the card to be ended by a person."""
    eid = str(entry["entity_id"])
    joined = dict(host.get("joined") or {})
    own = str(host.get("detail") or "").removesuffix(
        " ".join(joined.values())).strip()
    if eid not in joined:
        ends, also = card_ends._endings(host), card_ends._endings(entry)
        both = (ends + [e for e in also if e not in ends]
                if ends and also else [])
        host["fix"] = card_ends.with_ending(host.get("fix"), ends, both)
        own = card_ends.with_ending(own, ends, both)
        host.pop("clears_when", None)
        host.pop("clears_also", None)
        if both:
            host["clears_when"] = both[0]
        if len(both) > 1:
            host["clears_also"] = both[1:]
        # Ended by its own sensor reporting again, which says nothing of
        # the other half: from here the sweep over every entity it names
        # ends it.
        host.pop("stale", None)
    claim = textclip.shorten(
        str(entry.get("claim") or entry.get("text") or "").strip(), 200)
    joined[eid] = (claim if claim.endswith((".", "!", "?"))
                   else claim + ".")
    host["joined"] = joined
    host["detail"] = _with_joined(own, joined.values())
    mine = list(host.get("evidence") or [])
    theirs = list(entry.get("evidence") or [])[:findings_store.MAX_EVIDENCE // 2]
    evidence = findings_store._clean_evidence(mine[:findings_store.MAX_EVIDENCE - len(theirs)] + theirs)
    if evidence:
        host["evidence"] = evidence
    host.update(findings_store._subject_fields({**host, "about": [
        *(host.get("about") or []), eid, *(entry.get("about") or [])]}))


# A freezer or a fridge too warm for food is a check's own card
# (`safety.food_warm`): it says how warm and since when, tells again when it
# gets worse and ends itself when the food is cold again. brAIn's look at the
# same probe usually comes first, so its card about that reading gives way.
FOOD_CARD = "check:safety.food_warm"


def fold_food(items: list[dict]) -> set[int]:
    """Fold the Resident's own cards about a reading into the `FOOD_CARD` on
    the list about it, evidence and all, and return their ids. Never into one
    that is put away, which nobody sees and which says nothing when the food
    gets warmer. Never a card about another kind of fault on that probe (it
    stopped reporting), nor one a person has replied to, planned or put away
    (`findings_store._may_fold_away`)."""
    now = time.time()
    warm = {str(f.get("entity_id") or ""): f for f in items
            if f.get("source") == FOOD_CARD
            and f.get("status") in ("open", "needs_you")
            and not findings_store.is_snoozed(f, now)}
    gone: set[int] = set()
    for f in items:
        host = warm.get(str(f.get("entity_id") or "") or None)
        if (host is not None
                and f.get("source") == findings_store.RESIDENT_SOURCE
                and clean_fault(f.get("fault")) in ("", "reading")
                and findings_store._may_fold_away(f)):
            findings_store._take_in(host, f)
            gone.add(int(f.get("ts") or 0))
    return gone
