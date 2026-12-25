"""What a person's Wrong still answers: which later reports about the same thing
it covers, which are a different fault or further out than they were asked
about, and the owner's own words a look is handed.
"""
from __future__ import annotations

import hashlib

from answers import clean_fault
import findings_store


def live_about(entity_id: str, source: str) -> dict | None:
    """The open card a producer already has about this entity, or None."""
    want = (str(entity_id or "").strip(), str(source or "").strip())
    return next((f for f in findings_store._load() if all(want)
                 and f.get("status") in ("open", "needs_you")
                 and findings_store._folds_by_subject(f) == want), None)


def report_of(row: dict) -> dict | None:
    """The report brAIn already has of ``row``'s fault on its entity, from
    any producer, whether it is on the list or waiting for its look; else
    None."""
    want = str(row.get("entity_id") or "")
    return next((f for f in findings_store._load() if want
                 and str(f.get("entity_id") or "") == want
                 and f.get("status") in (*findings_store.LIVE_STATUSES,
                                         "triaging")
                 and _same_fault(f, row)), None)


def _same_fault(one: dict, other: dict) -> bool:
    """Whether two reports about one thing may be the same fault: the same
    kind (`answers.FAULTS`), or one of them does not say, which is every row filed
    before the word existed and every producer that has none."""
    a, b = clean_fault(one.get("fault")), clean_fault(other.get("fault"))
    return not a or not b or a == b


def _past_answer(answer: dict, entry: dict) -> bool:
    """Whether a report's reading is outside the range a Wrong explained
    (`explained`: from the usual to the reading the person was shown, a
    little wider): further out than anything they were asked about."""
    span = findings_store.clean_explained(answer.get("explained"))
    level = findings_store.clean_level(entry.get("level"))
    return bool(span and level is not None
                and not span[0] <= level <= span[1])


def _answer_covers(answer: dict, entry: dict) -> bool:
    """Whether a Wrong about a thing is an answer about this report on it:
    the same kind of fault, no further out than it was then."""
    return _same_fault(answer, entry) and not _past_answer(answer, entry)


def _subjects_answered_wrong() -> dict[tuple[str, str], list[dict]]:
    """The Wrongs somebody gave model-written reports, by what each was
    about.

    Only `ignored`: "not a problem here" is a statement about the house
    that a reworded report does not change, where a fix is a dated event
    and a re-report after it may be news (`_suppresses`'s argument)."""
    out: dict[tuple[str, str], list[dict]] = {}
    for e in findings_store._load_settled():
        if e.get("kind") != "ignored":
            continue
        subject = findings_store._folds_by_subject(e)
        if subject:
            out.setdefault(subject, []).append(e)
    return out


def answered_wrong_about(entity_id: str, source: str, *, faults=(),
                         level: float | None = None) -> dict | None:
    """The newest Wrong a person gave a ``source`` report about
    ``entity_id`` that covers what is about to be looked into, or None —
    the answer `add_many` folds that producer's next report about it into
    (`_subjects_answered_wrong`), read before a run is spent on one
    (`server._resident_investigate`). ``faults`` are the kinds the look
    could turn out to be about (`answers.FAULTS`; none given is any), ``level`` the
    reading it starts from."""
    want = (str(entity_id or "").strip(), str(source or "").strip())
    if not all(want):
        return None
    hits = [e for e in _subjects_answered_wrong().get(want, ())
            if any(_answer_covers(e, {"fault": fault, "level": level})
                   for fault in (tuple(faults) or ("",)))]
    return max(hits, key=lambda e: int(e.get("ts") or 0)) if hits else None


# How many of the owner's Wrong answers about one entity a look is handed.
OWNER_ANSWERS_PER_ENTITY = 3


def owner_answer_id(entry: dict, entity_id: str) -> str:
    """A short stable id for one Wrong answer about one entity: the same
    in every prompt that lists it, so a look's `relied_on` names it."""
    raw = f"{entry.get('key') or entry.get('text') or ''}|{entity_id}"
    return "w" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:6]


def wrong_answers_about(entities) -> dict[str, list[dict]]:
    """``{entity: [the Wrongs a person gave reports about it, with their
    reason]}``, newest first and at most `OWNER_ANSWERS_PER_ENTITY` each,
    whichever producer wrote the report (#2534). Each is the ledger entry
    with its `answer_id` (`owner_answer_id`). Only a Wrong that carries the
    owner's own words (`note`); a bare Wrong is the per-producer fold's
    (`answered_wrong_about`). An entity a report named among its `items`
    counts as well as its `entity_id`. What the words MEAN is the look's to
    judge (`resident.OWNER_ANSWERS_RULE`), never read here."""
    wanted = {str(e) for e in entities or () if e}
    if not wanted:
        return {}
    out: dict[str, list[dict]] = {}
    for e in findings_store._load_settled():
        if e.get("kind") != "ignored" or not str(e.get("note") or "").strip():
            continue
        named = {str(e.get("entity_id") or "").strip(),
                 *findings_store.clean_items(e.get("items"))} & wanted
        for eid in named:
            out.setdefault(eid, []).append(
                {**e, "answer_id": owner_answer_id(e, eid)})
    return {eid: sorted(rows, key=findings_store._wrong_at, reverse=True)[
        :OWNER_ANSWERS_PER_ENTITY] for eid, rows in out.items()}


def wrongs_about(source: str) -> list[dict]:
    """Every Wrong a person gave a ``source`` report about an entity,
    newest first: what a producer's record is scoped to
    (`server._resident_stand_down`, #1320)."""
    want = str(source or "").strip()
    hits = [e for e in findings_store._load_settled() if e.get("kind") == "ignored"
            and str(e.get("source") or "") == want
            and str(e.get("entity_id") or "").strip()]
    return sorted(hits, key=findings_store._wrong_at, reverse=True)


def newest_wrong(source: str) -> dict | None:
    """The newest Wrong the household gave a ``source`` report, as
    ``{"at", "text", "note", "said_by"}`` in the words the report was shown
    in, or None. One brAIn closed by itself (`note_author.kept`) is not
    theirs."""
    want = str(source or "").strip()
    hits = [e for e in findings_store._load_settled() if want
            and str(e.get("source") or "") == want
            and e.get("kind") == "ignored" and e.get("text")
            and not e.get("noted")]
    if not hits:
        return None
    e = max(reversed(hits), key=findings_store._wrong_at)
    return {"at": findings_store._wrong_at(e),
            "text": str(e.get("headline") or e["text"]),
            "note": str(e.get("note") or ""),
            "said_by": str(e.get("said_by") or "")}


def outgrown(entity_id: str, source: str, level) -> bool:
    """Whether a reading is further out than the one the newest Wrong about
    this thing explained (`_past_answer`)."""
    entry = answered_wrong_about(entity_id, source)
    return bool(entry) and _past_answer(entry, {"level": level})
