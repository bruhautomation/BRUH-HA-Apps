"""The line under a report that quotes what the household said before:
"You told brAIn: …".

It is there only when the answer was given about the same thing (the entity,
or its device under the same check) and the same kind of problem, and only in
the person's own words. An answer about another fault on that thing reads as
if this one had been waved away, and brAIn's own sentence in quotation marks
puts words in somebody's mouth.

The kind is read off structure: the check the answer was given under, or the
kind of fault an investigation named. Where neither says, the two reports have
to say the same thing (`says_the_same`). An answer about the whole of a thing
names no kind, so it is held to that too.
"""
from __future__ import annotations

import logging
import re
import time

import answers
import corrections
import fact_words
import facts_store
import findings_store
import textclip
from checks._util import SET_ASIDE_RULES

log = logging.getLogger("brain")

LEAD = "You told brAIn"
# How much of one remembered answer a report quotes, and how many of them.
QUOTE_CHARS = 160
QUOTES_MAX = 2
_EVERYTHING = frozenset({"*", *SET_ASIDE_RULES})
# What brAIn writes for an answer nobody put in words: the report again, or a
# fixed sentence. Its own shapes only.
_BRAINS_RE = re.compile(
    r'^(?:brAIn (?:reported|guessed): ".*|Not a problem in this home\b.*|'
    r"Not a problem here\.?|Not an issue here\.?|Stop watching .*|"
    r"you said this is not .*)$", re.S | re.I)
_TAIL_RE = re.compile(rf"\s*{LEAD}(?: about [^:“]+)?: “([^”]*)”\s*$")


def own_words(text) -> str:
    """What the person themselves said, out of a stored correction, or "" when
    it is only brAIn's words."""
    text = " ".join(str(text or "").split())
    noted = fact_words._TEMPLATE_RE.match(text)  # noqa: SLF001 — its own template
    if noted:
        text = noted.group("why").strip()
    if (not text or corrections.is_report_echo(text) or _BRAINS_RE.match(text)
            or facts_store.bare_acknowledgement(text)):
        return ""
    return text


def says_the_same(one, other, names=()) -> bool:
    """Whether two reports about one thing are about the same problem: half of
    what the first says beyond the thing's own name and figures."""
    words = findings_store._settled_words  # noqa: SLF001 — one word reader
    own = set().union(*(words(n) for n in names)) if names else set()
    theirs = {w for w in words(one) - own if not w.isdigit()}
    return bool(theirs) and (len(theirs & words(other)) / len(theirs)
                             >= findings_store.TURNED_DOWN_SHARE)


def same_kind(said: dict, report: dict, names=()) -> bool:
    """Whether an answer (`rows`) was about the kind of problem ``report`` is:
    ``{"check", "fault", "text"}``."""
    check, fault = report.get("check") or "", report.get("fault") or ""
    if check and said["check"] == check:
        return True
    if fault and said["fault"]:
        return said["fault"] == fault
    return says_the_same(said["about"], report.get("text"), names)


def rows(now: float | None = None) -> list[dict]:
    """Every live correction in the person's own words, newest first:
    ``{"entities", "text", "check", "fault", "about"}``. ``check`` is "" for
    an answer about everything a thing does. Unreadable is none."""
    now = time.time() if now is None else float(now)
    try:
        stored = facts_store.export_rows()
    except Exception as exc:  # noqa: BLE001 — a quote never costs a report
        log.debug("could not read what the household said: %s", exc)
        return []
    out = []
    for row in sorted(stored, key=lambda r: -int(r.get("ts") or 0)):
        if (str(row.get("source") or "") != corrections.SOURCE
                or facts_store._expired(row, now)):  # noqa: SLF001
            continue
        text = own_words(row.get("said_words") or row.get("text"))
        if not text:
            continue
        rule = str(row.get("predicate") or "")
        check = rule.removeprefix(facts_store.EXCEPTION_PREFIX) \
            if rule.startswith(facts_store.EXCEPTION_PREFIX) else ""
        out.append({
            "entities": [str(s) for s in row.get("subjects") or [row.get("subject")]
                         if facts_store.subject_kind(str(s or "")) == "entity"],
            "text": text, "check": "" if check in _EVERYTHING else check,
            "fault": answers.clean_fault(row.get("cause")),
            "about": " ".join(str(row.get("about") or "").split())})
    return out


def quotes(report: dict, entities, stored: list[dict], *, family=(), names=(),
           limit: int = QUOTES_MAX) -> list[str]:
    """What the household said about ``entities`` and this kind of problem,
    each quote whole. ``family`` is the rest of their device, whose answers
    count only under the same check."""
    entities, family, out = set(entities), set(family), []
    detail = str(report.get("detail") or "")
    for said in stored:
        here = entities & set(said["entities"])
        if not here and not (family & set(said["entities"]) and report.get("check")
                             and said["check"] == report["check"]):
            continue
        if not same_kind(said, report, names):
            continue
        text = textclip.whole_sentences(said["text"], QUOTE_CHARS)
        if text and text not in detail and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def with_quotes(detail, said, thing: str = "") -> str:
    """``detail`` with each of ``said`` quoted after it."""
    lead = f"{LEAD} about {thing}" if thing else LEAD
    return " ".join([p for p in (str(detail or "").rstrip(),) if p]
                    + [f"{lead}: “{q}”" for q in said])


@findings_store._mutates  # noqa: SLF001 — a report's own last line, put right
def settle(names: dict) -> int:
    """Take off open reports the quotes an earlier release put there that this
    one would not: an answer about something else, or brAIn's own words. How
    many reports changed. A check writes its own again each pass."""
    items = findings_store._load()  # noqa: SLF001
    changed, stored = 0, None
    for row in items:
        detail = str(row.get("detail") or "")
        if str(row.get("source") or "").startswith("check:") \
                or f"{LEAD}: “" not in detail:
            continue
        body, kept = detail, []
        while found := _TAIL_RE.search(body):
            kept.insert(0, found.group(1))
            body = body[:found.start()]
        if not kept:
            continue
        stored = rows() if stored is None else stored
        eid = str(row.get("entity_id") or "")
        about = [eid] if eid else [str(e.get("entity") or "") for e in
                                   row.get("evidence") or () if isinstance(e, dict)]
        good = quotes({"fault": row.get("fault"),
                       "text": f"{row.get('claim') or ''} {row.get('text') or ''}"},
                      about, stored, names=_called(about, names), limit=99)
        now = with_quotes(body, [q for q in kept if q in good])
        if now != detail:
            row["detail"] = now
            changed += 1
    if changed:
        findings_store._write(items)  # noqa: SLF001
    return changed


def _called(entities, names: dict) -> list[str]:
    return [str((names.get(e) or {}).get(k) or "") for e in entities
            for k in ("name", "device_name") if (names.get(e) or {}).get(k)]


def case(row: dict, entities, names: dict) -> dict:
    """An investigation's case, or a note a fix left, with what the household
    said about its own thing and this problem at the end of its detail
    (#1665). Never raises: a quote never costs a case."""
    try:
        eid = str(row.get("entity_id") or "")
        about = [eid] if eid else [str(e) for e in entities or () if e]
        said = quotes({"fault": answers.clean_fault(row.get("fault")),
                       "detail": row.get("detail"),
                       "text": f"{row.get('claim') or ''} {row.get('text') or ''}"},
                      about, rows(), names=_called(about, names))
    except Exception as exc:  # noqa: BLE001
        log.debug("could not read the corrections for a case: %s", exc)
        return row
    return {**row, "detail": with_quotes(row.get("detail"), said)} if said else row


__all__ = ["LEAD", "case", "own_words", "quotes", "rows", "same_kind",
           "says_the_same", "settle", "with_quotes"]
