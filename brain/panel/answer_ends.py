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

# The end of the text of a card about several calculated readings
# (`checks/_blank.py`); what comes before it is only the first one's name.
BLANK_TAIL = (" and other calculated readings have been unavailable for more "
              "than a day")
_GONE_SOURCE = "check:dev.unavailable"

# When a thing began, in the places the checks write it: the start of a detail
# (`_gone.lead`, `doors._began`), and after "been unavailable" or "no value" in
# a row about several. Nowhere else, where a length is what the report says.
_DAY_SAID = (r"since (?:\d{1,2} [A-Z][a-z]{2}\b(?: \d{4})?"
             r"(?: at \d{1,2}:\d\d(?: ?[AP]M)?)?|\d{1,2}:\d\d(?: ?[AP]M)?|"
             r"an unknown time)")
_WHEN_RE = re.compile(
    rf"(?:^|(?<=been unavailable )|(?<=no value ))"
    rf"(?:{_DAY_SAID}|for at least \d+ days?)(?=[.,;:]|$)"
    r"|^stuck for (?:at least )?\d+ days?(?=:)", re.I)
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


def blank_cards(rows: list[dict], ledger: list[dict], now: float,
                absent_s: float) -> tuple[list[dict], list[str]]:
    """The cards and standing answers about blank readings, for the check to
    go on using their words: ``[{text, items, at, answered, group}]`` with the
    answered ones first, and every text already spoken for. ``at`` is when an
    answer was given: it covers what was blank then, not a later time."""
    out, texts = [], []
    for e in ledger:
        if e.get("source") != _GONE_SOURCE:
            continue
        text = str(e.get("text") or "")
        lapsed = bool(e.get("lapsed_at")) and not e.get("came_back_at")
        if not lapsed:
            texts.append(text)
            out.append({"text": text, "items": _about(e), "answered": True,
                        "at": float(e.get("ts") or 0),
                        "group": text.endswith(BLANK_TAIL)})
    for f in rows:
        if f.get("source") != _GONE_SOURCE:
            continue
        text = str(f.get("text") or "")
        texts.append(text)
        group = text.endswith(BLANK_TAIL)
        asleep = float(f.get("snoozed_until") or 0) > now
        # A card about one reading that nobody has dealt with may still
        # become part of the one about all that went with it.
        if group or asleep or f.get("status") not in ("open", "triaging"):
            hold = f.get("snooze_hold")
            away = {e for e, at in ((hold.get("away") or {}).items()
                    if isinstance(hold, dict) else ())
                    if now - at < absent_s}
            out.append({"text": text, "group": group, "at": None,
                        "items": _about(f) | away,
                        "answered": asleep or f.get("status") not in (
                            "open", "triaging", "held")})
    return sorted(out, key=lambda c: not c["answered"]), texts


def _about(entry: dict) -> set[str]:
    return {str(e) for e in (entry.get("entity_id"),
                             *(entry.get("items") or ())) if e}


def same_group(cur: dict, new_items, absent_s: float,
               now: float | None = None) -> bool:
    """Whether a re-report of a card about several blank readings, held by
    "don't remind me", names none it was not held for. One that comes back is
    kept in the hold's ``away`` for ``absent_s``, as a whole card is
    (`findings_store._hold_absences`)."""
    hold = cur.get("snooze_hold")
    if not isinstance(hold, dict) or not str(
            cur.get("text") or "").endswith(BLANK_TAIL):
        return False
    now = time.time() if now is None else now
    was, new = _about(cur), set(new_items)
    away = {e: at for e, at in (hold.get("away") or {}).items()
            if now - at < absent_s}
    known = new <= was | set(away)
    hold["away"] = {e: away.get(e, int(now)) for e in (was | set(away)) - new}
    return known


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


__all__ = ["BLANK_TAIL", "after_pass", "blank_cards", "expired_rules", "over",
           "same_group", "without_when"]
