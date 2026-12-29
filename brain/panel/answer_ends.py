"""When an answer that kept something quiet comes to an end.

A Wrong, a Done, "don't remind me", a rule until a date: each holds for a
while and then ends, by a recovery, by its date, by the report changing or by
somebody taking it back. The next report then reads as the answer having been
ignored, so the end is written on the decision trail (kind ``answer_over``)
by whatever ended it, with when and why. Nothing here decides anything.
"""
from __future__ import annotations

import logging
import re
import time

log = logging.getLogger("brain.answers")

KIND = "answer_over"
# How long after its end an answer's end is still worth writing down: a rule
# past its date is read again on every pass.
FRESH_S = 7 * 86400

_SAID = {"ignored": "you marked this wrong", "fixed": "you said it was done",
         "accepted": "you put this on your list"}

# The day a check says a thing began, or how long it has gone on, and the
# line about a restart: a report that says those otherwise is the same report
# (`findings_store.names_moved`). One shape each, all written by code.
_WHEN_RE = re.compile(
    r"\b(?:since (?:at least )?(?:\d{1,2} [A-Z][a-z]{2}\b(?: \d{4})?"
    r"(?: at \d{1,2}:\d\d(?: ?[AP]M)?)?|\d{1,2}:\d\d(?: ?[AP]M)?|"
    r"an unknown time)"
    r"|(?:stuck )?for (?:at least )?\d+ (?:days?|hours?))(?=[.,;:]|$)", re.I)
_RESTART_RE = re.compile(
    r" ?It went unavailable right after Home Assistant restarted, so [^.]*"
    r" is the first thing to try\.")


def without_when(detail) -> str:
    """A check's detail with when it began left out."""
    return _WHEN_RE.sub("", _RESTART_RE.sub("", str(detail or "")))


def _day(ts) -> str:
    import numfmt  # noqa: PLC0415 — panel-local, a leaf
    return numfmt.day(ts)


def _write(rows: list[dict]) -> None:
    if not rows:
        return
    try:
        import decision_trail  # noqa: PLC0415 — it reads this package's stores
        decision_trail.note_many(rows)
    except Exception as exc:  # noqa: BLE001 — a lost line ends nothing
        log.debug("could not write that an answer ended: %s", exc)


def _row(entry: dict, reason: str) -> dict:
    source = str(entry.get("source") or "")
    items = [i for i in entry.get("items") or () if isinstance(i, str)
             and "." in i and ":" not in i]
    return {"kind": KIND, "subject": str(entry.get("entity_id") or ""),
            "check": source.removeprefix("check:"), "source": source,
            "text": str(entry.get("text") or ""), "entities": items,
            "reason": reason}


def over(entry: dict, why: str) -> None:
    """One answer ended: ``entry`` is its ledger entry or its held row."""
    said = _SAID.get(str(entry.get("kind") or ""),
                     "you asked not to be reminded of this")
    at = entry.get("wrong_at") or entry.get("ts") or 0
    hold = entry.get("snooze_hold")
    if isinstance(hold, dict):
        at = hold.get("at") or at
    _write([_row(entry, f"{said}{f' on {_day(at)}' if at else ''}, and that "
                        f"ended: {why}")])


def after_pass(items: list[dict], gone: list[dict],
               now: float | None = None) -> None:
    """The snoozes whose time ran out in the last day, and the held cards a
    pass took off the list because the check stopped reporting them."""
    now = time.time() if now is None else now
    rows = []
    for f in items or ():
        until = float(f.get("snoozed_until") or 0)
        if now - 86400 < until <= now:
            rows.append(_row(f, "you put this off until "
                                f"{_day(until)}, and that time has passed"))
    for f in gone or ():
        if isinstance(f.get("snooze_hold"), dict):
            rows.append(_row(f, "you asked not to be reminded of this, and "
                                "the check has not found it for some days, "
                                "so it counts as over"))
    _write(rows)


def expired_rules(now: float) -> dict[str, dict[str, str]]:
    """``{entity: {check: day}}``: the rules a person gave an end date that
    passed inside `FRESH_S`, for `House.should_report` to say so when the
    check reports the thing again. Unreadable is none."""
    import facts_store  # noqa: PLC0415 — panel-local
    from checks._util import parse_ts  # noqa: PLC0415
    out: dict[str, dict[str, str]] = {}
    for row in facts_store.export_rows():
        predicate = str(row.get("predicate") or "")
        if not predicate.startswith(facts_store.EXCEPTION_PREFIX) \
                or not facts_store._expired(row, now):  # noqa: SLF001
            continue
        ended = parse_ts(str(row.get("expires") or ""))
        if ended is None or now - ended > FRESH_S + 86400:
            continue
        check = predicate[len(facts_store.EXCEPTION_PREFIX):].strip()
        for eid in row.get("subjects") or [row.get("subject")]:
            if check and eid:
                out.setdefault(str(eid), {})[check] = _day(ended)
    return out


__all__ = ["after_pass", "expired_rules", "over", "without_when"]
