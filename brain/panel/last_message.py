"""What a scheduled message last did, and what the last one said.

The morning brief and the weekly report say nothing most of the time, on
purpose, so three moments that sound like one are three: when brAIn last
looked, when a message last went out, and when the text still on the page
was written. One stamp for all of them put this morning's time beside an
older morning's words after every quiet morning.

So each message keeps one record, written whole (`schedule_store`): the text,
its reasons and its time are set together and by nothing else, and how the
last look ended says when that was.
"""
from __future__ import annotations

import logging
import time

import deliveries
import schedule_store

log = logging.getLogger("brain")

SENT = "sent"
NOTHING = "nothing"     # it looked, and there was nothing worth saying
FAILED = "failed"       # there was, and `why` says why no message was made
UNSENT = "unsent"       # one was made, and `why` says why it may not have come
ENDINGS = (SENT, NOTHING, FAILED, UNSENT)

_KEPT = ("last_checked", "last_sent", "last_text", "written_at",
         "last_reasons", "outcome")


def _number(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _outcome(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    how = raw.get("how") if raw.get("how") in ENDINGS else ""
    return {"how": how, "why": str(raw.get("why") or "") if how else "",
            "at": _number(raw.get("at")) if how else 0.0}


def _before_the_split(name: str) -> dict:
    """The record of an install whose one stamp said both that brAIn looked
    and that a message went. What it held is when brAIn looked; when the
    text was written and sent is the delivery ledger's to say, and 0 where
    it does not."""
    rows = [r for r in deliveries.fold() or () if r.get("kind") == name]
    return {
        "last_checked": schedule_store.get(f"{name}_last_sent"),
        "last_text": schedule_store.get_text(f"{name}_last_text"),
        "written_at": rows[0].get("at") if rows else 0,
        "last_sent": next((r.get("at") for r in rows if r.get("ok", True)), 0),
    }


def load(name: str) -> dict:
    """The record of the message called ``name`` ("brief", "weekly")."""
    raw = schedule_store.get_record(name) or _before_the_split(name)
    text = raw.get("last_text") if isinstance(raw.get("last_text"), str) else ""
    return {
        # What keeps it to one look a day (or a week), and where "new since
        # the last one" starts.
        "last_checked": _number(raw.get("last_checked")),
        "last_sent": _number(raw.get("last_sent")),
        "last_text": text,
        "written_at": _number(raw.get("written_at")) if text else 0.0,
        "last_reasons": [str(r) for r in raw.get("last_reasons") or ()
                         if isinstance(r, str)] if text else [],
        "outcome": _outcome(raw.get("outcome")),
    }


def _save(state: dict, name: str) -> None:
    schedule_store.set_record(name, {
        **{k: state[k] for k in _KEPT},
        "last_text": state["last_text"][:schedule_store.TEXT_MAX]})


async def look(state: dict, name: str, now: float, run, *,
               pressed: bool = False) -> str:
    """One look, from its stamp to how it ended. ``run`` is handed when brAIn
    last looked and answers ``(how, why)``.

    Stamped before the run, not after: one that takes minutes must not let
    the next tick start a second, and one that failed is still this morning's
    (or this week's), because retrying it all morning is worse. A ``pressed``
    look that sends nothing puts the stamp back: asking by hand on a Saturday
    and finding the week empty must not cancel Sunday's report.
    """
    before = state["last_checked"]
    state["last_checked"] = float(now)
    if not pressed:
        _save(state, name)
    state["running"] = True
    how, why = FAILED, "brAIn stopped while it was writing it"
    try:
        how, why = await run(before)
    except Exception:
        why = "something went wrong while brAIn was writing it"
        raise
    finally:
        state["running"] = False
        if pressed and how != SENT:
            state["last_checked"] = before
        state["outcome"] = {"how": how, "why": why, "at": time.time()}
        if how == SENT:
            state["last_sent"] = state["outcome"]["at"]
        _save(state, name)
        log.log(logging.WARNING if how in (FAILED, UNSENT) else logging.INFO,
                "%s: %s%s", name, how, f" ({why})" if why else "")
    return how


def wrote(state: dict, name: str, text: str, when: float, reasons=()) -> None:
    """The text, what it is about and when it was written: always together."""
    state.update(last_text=str(text or ""), written_at=float(when),
                 last_reasons=list(reasons or ()))
    _save(state, name)


def failure(state: dict) -> str:
    """Why the last look made no message though it meant to, or "". One
    that was made and not delivered is the delivery ledger's to report."""
    end = state["outcome"]
    return end["why"] if end["how"] == FAILED else ""


def report(state: dict) -> dict:
    """The record as a route answers it, whole seconds."""
    end = state["outcome"]
    return {"last_checked": int(state["last_checked"]),
            "last_sent": int(state["last_sent"]),
            "outcome": {**end, "at": int(end["at"])},
            "text": state["last_text"],
            "written_at": int(state["written_at"])}


__all__ = ["ENDINGS", "FAILED", "NOTHING", "SENT", "UNSENT", "failure",
           "load", "look", "report", "wrote"]
