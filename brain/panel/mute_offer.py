"""A rule the scorecard says is wrong about this house, offered for muting.

A producer whose reports are marked Wrong nearly every time is the
household saying the RULE is wrong, and the only answers the Findings tab
had were Wrong one row at a time (which settles one wording) or finding
the scorecard's mute press. Nothing offered it. This reads the scorecard
and files ONE question per producer, and one at a time: "stop hearing
about things like this?", whose Yes is the existing mute
(`server._mute_source`).

Never automatic: a mute is the person's decision, so nothing here mutes.
No is remembered, and the same producer is asked again only when its
record has changed materially (at least twice the Wrongs it had when it
was declined). Deterministic and free, so no gate; a producer that
cannot be muted (`cases.UNMUTABLE_SOURCES`, passed in), is already muted,
or is one of the question-asking producers themselves is never asked
about. A pure module: the caller files and records.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import atomic_write
import mutes
import numfmt
import plain_words

log = logging.getLogger("brain.mute_offer")

STORE = Path(os.environ.get("BRAIN_MUTE_OFFERS", "/data/mute-offers.json"))
SOURCE = "mute_offer"
SOURCE_TITLE = "Rule suggestions"

MIN_ENDINGS = 4
MIN_WRONG_SHARE = 0.75
RE_ASK_DAYS = 28
MAX_SUBJECTS = 200
# How much of a report's words, and of the reason given for it, is quoted.
MAX_EXAMPLE = 140
MAX_NOTE = 160
# The producers that ask questions of their own are never the subject of one.
SELF_SOURCES = frozenset({SOURCE, "notify_policy"})
TEXT_PREFIX = "Stop raising "
# How an offer was keyed before it named the rule: by its source id. A row
# filed that way is still found.
LEGACY_TEXT_PREFIX = "Mute suggestion about "


def load() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data: dict) -> None:
    if not STORE.parent.is_dir():
        return
    if len(data) > MAX_SUBJECTS:
        keep = sorted(data.items(), key=lambda kv: float(
            (kv[1] or {}).get("at") or 0))[-MAX_SUBJECTS:]
        data = dict(keep)
    try:
        atomic_write.write_json(STORE, data)
    except OSError as exc:
        log.info("could not write the mute suggestions: %s", exc)


def qualifies(row: dict) -> bool:
    """Enough endings, mostly Wrong, and the latest one a Wrong — a rule
    somebody last agreed with has changed or been fixed since."""
    total = int(row.get("total") or 0)
    wrong = int(row.get("wrong") or 0)
    return (total >= MIN_ENDINGS and wrong >= MIN_WRONG_SHARE * total
            and row.get("last") == "wrong")


def due(state: dict, row: dict, now: float, live_ts: set[int]) -> bool:
    rec = state.get(row["source"])
    if not isinstance(rec, dict):
        return True
    if rec.get("answer") == "accepted":
        return False
    if isinstance(rec.get("ts"), int) and rec["ts"] in live_ts:
        return False
    if rec.get("answer") == "declined":
        return int(row.get("wrong") or 0) >= 2 * max(1, int(rec.get("wrong") or 0))
    return now - float(rec.get("at") or 0) >= RE_ASK_DAYS * 86400


def plan(scorecard: list[dict], state: dict, now: float, live_ts: set[int],
         muted: set[str], excluded: frozenset | set = frozenset(),
         newest_wrong=lambda source: None) -> list[dict]:
    """The one offer to file now, as a list, or []: none while an earlier
    one waits. ``newest_wrong`` answers for a producer with the last report
    of its the household marked wrong (`past_answers.newest_wrong`)."""
    if waiting(state, live_ts):
        return []
    for row in scorecard or []:
        source = str(row.get("source") or "")
        if (not source or source in muted or source in excluded
                or source in SELF_SOURCES or not qualifies(row)
                or not due(state, row, now, live_ts)):
            continue
        name = plain_words.producer_name(source, str(row.get("title") or source))
        wrong, total = int(row["wrong"]), int(row["total"])
        last = newest_wrong(source)
        return [{
            "source": source, "wrong": wrong, "total": total,
            "row": {
                # The subject and never the counts, or the store's dedupe
                # would see a new question every time a number moved — and
                # the rule by its NAME, never its id ("Mute suggestion about
                # check:base.unusual" was the key on the screen).
                "text": f"{TEXT_PREFIX}“{name}”?",
                # The thing itself, and that it was marked wrong: read
                # alone, its own words would be a fault reported now.
                "claim": (f"You marked {mutes.quoted(last['text'], MAX_EXAMPLE)}"
                          f" and {wrong - 1} more like it wrong."
                          if last else
                          f"You marked {wrong} reports about “{name}” wrong.")
                         + " Stop hearing about things like this?",
                "detail": _detail(wrong, total, last, now),
                "kind": "question", "severity": "info", "stakes": "low",
                "fixable": False, "source": SOURCE,
                "source_title": SOURCE_TITLE, "entity_id": "", "evidence": [],
            },
        }]
    return []


def waiting(state: dict, live_ts: set[int]) -> bool:
    """Whether an offer filed earlier is still on the list, by the id it was
    filed under. The question about an old mute is kept apart, in `mutes`."""
    return any(isinstance(rec, dict) and rec.get("ts") in live_ts
               for rec in state.values())


def _detail(wrong: int, total: int, last: dict | None, now: float) -> str:
    """What the question says: when and why one was last marked wrong, the
    count, what Yes and No do, and where to undo a Yes."""
    said = "" if not last else (
        f"The latest was marked wrong on {numfmt.day(last['at'], now=now)}"
        + mutes.reason_given(last, MAX_NOTE) + " ")
    return (f"{said}Of the {total} like it you have answered, {wrong} were "
            "marked wrong. \u201cStop these\u201d also takes what is open off "
            f"the list. To start them again, {mutes.RESTORE} "
            "\u201cKeep them coming\u201d changes nothing, and brAIn will not "
            "ask again unless many more are marked wrong.")


def record_asked(state: dict, source: str, ts: int, wrong: int, total: int,
                 now: float, *, text: str = "") -> dict:
    state[source] = {"ts": int(ts), "at": int(now), "wrong": int(wrong),
                     "total": int(total), "answer": ""}
    if text:
        state[source]["text"] = str(text)[:400]
    return state


def source_for_finding(state: dict, finding: dict) -> str:
    """The producer an offer is about: by the row's id, then by its words,
    then — for a row filed the old way — the id its text ended with."""
    ts = finding.get("ts")
    text = str(finding.get("text") or "")
    for source, rec in state.items():
        if isinstance(rec, dict) and rec.get("ts") == ts:
            return source
    for source, rec in state.items():
        if isinstance(rec, dict) and text and rec.get("text") == text:
            return source
    if text.startswith(LEGACY_TEXT_PREFIX):
        return text[len(LEGACY_TEXT_PREFIX):]
    return ""
