"""Whether the household said not to hear that one reading is unusual, and
the sentence that says so.

`base.unusual` is the rule that files such a reading, and a mute on it used
to stop that rule alone: the same deviation still started a closer look, and
still came back as brAIn's own question. Everything that starts a look or
files a report about a reading asks here. It covers the DEVIATION, never the
device: the same entity falling silent, a job that did not run or a fault it
reports are other faults, and what presses (safety, food, water, bad air, a
dangerous temperature) is the caller's to keep out before asking.
"""
from __future__ import annotations

import logging
import time

import corrections
import findings_store
import settings_store
import textclip
from checks._util import House

log = logging.getLogger("brain.unusual_mute")

CHECK = "base.unusual"
SOURCE = f"check:{CHECK}"


def rule_muted() -> bool:
    """"Stop raising these", pressed on the rule itself."""
    try:
        return SOURCE in settings_store.muted()
    except Exception as exc:  # noqa: BLE001 - what cannot be read mutes nothing
        log.debug("could not read the mutes: %s", exc)
        return False


def put_off(now: float) -> dict[str, dict]:
    """``{entity: card}`` for the unusual readings whose own card somebody
    muted, for a while or until it changes."""
    try:
        return {str(f.get("entity_id")): f for f in findings_store.list_all()
                if f.get("source") == SOURCE and f.get("entity_id")
                and findings_store.is_snoozed(f, now)}
    except Exception as exc:  # noqa: BLE001 - as above
        log.debug("could not read the muted cards: %s", exc)
        return {}


RULE_SAID = ("You asked brAIn to stop raising readings outside their usual "
             "range, so it left this one alone.")


def card_said(card: dict) -> str:
    said = textclip.shorten(str(card.get("claim") or card.get("text") or ""), 120)
    return (f"You muted \u201c{said}\u201d, so brAIn left the "
            "same reading alone.")


def answer_said(rule: dict | None) -> str:
    """A standing answer about this entity, in the owner's words when kept."""
    words = " ".join(str((rule or {}).get("text") or "").split())
    return ("You said readings outside the usual range are not a problem here"
            + (f" (\u201c{textclip.shorten(words, 120)}\u201d)" if words else "")
            + ", so brAIn left this one alone.")


def why(eid: str, now: float | None = None) -> tuple[str, str]:
    """``(decision trail kind, sentence)`` when nobody is to hear that
    ``eid`` reads unusually, or ``("", "")``."""
    now = time.time() if now is None else now
    if rule_muted():
        return "mute", RULE_SAID
    card = put_off(now).get(eid)
    if card:
        return "mute", card_said(card)
    try:
        rule = House({"corrections": corrections.scope_map(now)}).withheld_by(
            eid, CHECK)
    except Exception as exc:  # noqa: BLE001 - as above
        log.debug("could not read the answers about %s: %s", eid, exc)
        return "", ""
    return ("exception", answer_said(rule)) if rule is not None else ("", "")


def covers(case: dict, cited: set[str], readings: set[str]) -> bool:
    """Whether a case is about a reading being unusual, the one thing a mute
    covers. The run's own word for the fault says it; a question with no word
    is one when numbers (``readings``) are all it cites."""
    fault = str(case.get("fault") or "")
    if fault:
        return fault == "reading"
    return (str(case.get("kind") or "") == "question" and bool(cited)
            and cited == readings)
