"""brAIn's own list: what it means to do next, and what it did on its own.

The owner (#1903): brAIn reacts but does not drive. It had no list of its
own, nothing that picked the next improvement while the house was quiet,
and no record of what it did unasked — and a request left unfinished in
the chat was forgotten the moment the conversation went quiet.

This is not a second store of work. Every item is something brAIn
already keeps:

  * an open **proposal** (`proposals.py`): a change brAIn composed in
    code from what the house did — a habit, an override, a habit that
    belongs in a routine already running — waiting for a yes;
  * a **chat request left unfinished**, read from the conversation's own
    shape, never from its words (`unfinished`): the last thing the person
    asked was followed by a step that needed a yes and did not get one, a
    plan that was offered and never started, or a turn that failed — and
    then the conversation went quiet.

What this module adds is the order, the one-a-night pick, and the log of
what the nightly step did with each item (applied, offered, refused), so
the panel can show the list and the weekly note can say what shipped.

**The nightly step decides nothing here.** It acts only on a proposal a
producer composed in code (`WORKABLE_SOURCES`), and only through the
accept path a person's press takes — write, reload, verify, Undo — after
the server's own floors and house rules (`server._own_work_verdict`). With
"Let brAIn act without asking" off, the proposal stays a proposal: the
step changes nothing. A chat request is never worked unattended: what the
person asked for is words, and words never choose an action here.

Pure over what it is handed, except `load`/`save`/`record`/`drop`.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import atomic_write
import textclip

log = logging.getLogger("brain.backlog")

STORE = Path(os.environ.get("BRAIN_BACKLOG_FILE", "/data/backlog.json"))

# A conversation quiet this long has ended; younger, somebody may still be
# in it, and an item about a conversation in progress is a nag.
QUIET_S = 6 * 3600
# An unfinished request older than this is not a promise anyone remembers.
CHAT_KEEP_S = 21 * 86400
MAX_CHAT_ITEMS = 6
MAX_LOG = 200
# What the panel shows of the log.
DONE_DAYS = 14
TITLE_MAX = 140

# The producers whose proposals are composed in code from the house's own
# record — never from a model's text — and so may be worked at night. A
# playbook stays a person's (its whole point is that the asking happens
# once, in advance, on a card); a scene, a one-off, a card's own suggestion
# and a typed rule stay theirs too.
WORKABLE_SOURCES = frozenset({"routine", "routine_join", "condition"})

# What the nightly step did with an item.
APPLIED = "applied"      # written, reloaded, verified; Undo in History
OFFERED = "offered"      # left as a proposal for the household
REFUSED = "refused"      # a floor or a house rule said no; nothing changed
FAILED = "failed"        # the accept path could not honour it
OUTCOMES = (APPLIED, OFFERED, REFUSED, FAILED)

# Why a chat request reads as unfinished, in the words the list shows.
WHY_DENIED = "A step needed your yes and did not get one."
WHY_PLAN = "A plan was offered and never started."
WHY_FAILED = "The answer did not finish."


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def load(path: Path | None = None) -> dict:
    """`{"log": [...], "dropped": [...], "night": ""}`, however it failed."""
    target = path or STORE
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {
        "log": [r for r in data.get("log") or [] if isinstance(r, dict)],
        "dropped": [str(x) for x in data.get("dropped") or []][-200:],
        "night": str(data.get("night") or ""),
    }


def _save(data: dict, path: Path | None = None) -> None:
    atomic_write.write_json(path or STORE, {
        "log": data["log"][-MAX_LOG:], "dropped": data["dropped"][-200:],
        "night": data["night"]})


def record(entry: dict, night: str, path: Path | None = None) -> dict:
    """Write what tonight's step did, and mark the night as worked.

    Written whatever the outcome, before anything else is tried: a restart
    at three in the morning must not work a second item the same night.
    """
    target = path or STORE
    row = {
        "at": int(entry.get("at") or time.time()),
        "night": night,
        "item": str(entry.get("item") or "")[:80],
        "title": textclip.clip(str(entry.get("title") or ""), TITLE_MAX),
        "source": str(entry.get("source") or "")[:40],
        "outcome": entry.get("outcome") if entry.get("outcome") in OUTCOMES
        else FAILED,
        "reason": textclip.clip(str(entry.get("reason") or ""), 300),
        # Left for a person for a reason that does not change overnight (a
        # house rule that says ask): never picked again.
        "held": bool(entry.get("held")),
    }
    with atomic_write.locked(target):
        data = load(target)
        data["log"].append(row)
        data["night"] = night
        _save(data, target)
    return row


def mark_night(night: str, path: Path | None = None) -> None:
    """A night with nothing to work is still a night worked."""
    target = path or STORE
    with atomic_write.locked(target):
        data = load(target)
        data["night"] = night
        _save(data, target)


def drop(item_id: str, path: Path | None = None) -> bool:
    """The household took a chat request off the list."""
    item_id = str(item_id or "")[:120]
    if not item_id.startswith("chat:"):
        return False
    target = path or STORE
    with atomic_write.locked(target):
        data = load(target)
        if item_id not in data["dropped"]:
            data["dropped"].append(item_id)
        _save(data, target)
    return True


# ---------------------------------------------------------------------------
# A chat request left unfinished, from the conversation's shape
# ---------------------------------------------------------------------------

def unfinished(events: list[dict], now: float,
               finding_open=None) -> dict | None:
    """The person's last request, if the conversation ended without it done.

    Structure only: which events followed the last thing the person typed.
    A refused or unanswered approval (`tool_result` marked `denied`), a
    `plan` resolution offered about a finding that is still open and not
    being planned (`finding_open(ts)`), or a turn that ended in an error
    notice — and nothing typed since, and the conversation quiet for
    `QUIET_S`. A turn somebody stopped is not unfinished: Stop is an answer.
    """
    events = [e for e in events or [] if isinstance(e, dict)]
    last_user = None
    for i, e in enumerate(events):
        if e.get("type") == "user" and str(e.get("text") or "").strip():
            last_user = i
    if last_user is None:
        return None
    last_ts = max(float(e.get("ts") or 0) for e in events)
    if now - last_ts < QUIET_S or now - last_ts > CHAT_KEEP_S:
        return None
    tail = events[last_user + 1:]
    why = ""
    if any(e.get("type") == "tool_result" and e.get("denied") for e in tail):
        why = WHY_DENIED
    elif any(e.get("type") == "resolutions"
             and any(isinstance(o, dict) and o.get("verb") == "plan"
                     for o in e.get("options") or [])
             for e in tail) and finding_open is not None and finding_open():
        why = WHY_PLAN
    elif tail and tail[-1].get("type") == "notice" \
            and tail[-1].get("level") == "error":
        why = WHY_FAILED
    if not why:
        return None
    asked = events[last_user]
    return {"text": " ".join(str(asked.get("text") or "").split()),
            "at": float(asked.get("ts") or last_ts),
            "seq": int(asked.get("seq") or 0), "why": why}


def chat_item(session_id: str, found: dict) -> dict:
    return {
        "id": f"chat:{session_id}:{found['seq']}",
        "kind": "chat",
        "title": textclip.shorten(found["text"], TITLE_MAX),
        "why": found["why"],
        "at": int(found["at"]),
        "session_id": session_id,
        "workable": False,
        "needs": "Only you can pick this up: what to do was asked in words.",
    }


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------

def proposal_item(row: dict) -> dict:
    source = str(row.get("source") or "")
    workable = source in WORKABLE_SOURCES and bool(row.get("config"))
    return {
        "id": f"proposal:{int(row.get('ts') or 0)}",
        "kind": "proposal",
        "title": textclip.clip(str(row.get("title") or ""), TITLE_MAX),
        "why": textclip.shorten(str(row.get("why") or ""), 300),
        "at": int(int(row.get("ts") or 0) / 1000),
        "ts": int(row.get("ts") or 0),
        "source": source,
        "workable": workable,
        "needs": "" if workable else
        "This kind of change is always yours to accept.",
    }


def items(proposal_rows: list[dict], chats: list[dict],
          dropped=(), refused=(), waiting=()) -> list[dict]:
    """The whole list, in the order brAIn works it.

    What brAIn can work at night first, oldest first (a list worked from
    the top must not starve what has waited longest), then what only the
    household can pick up. A proposal a floor or a house rule refused is
    not picked again (`refused`): it stays on the list for a person. One
    already offered while brAIn may not act without asking (`waiting`) is
    not offered again every night; it is picked again once it may."""
    dropped = set(dropped or ())
    refused = set(refused or ())
    waiting = set(waiting or ())
    out = [proposal_item(r) for r in proposal_rows or []
           if r.get("status") in ("proposed", "trialling")]
    for it in out:
        if it["id"] in refused:
            it["workable"] = False
            it["needs"] = "Your house rules or protected list keep this yours."
        elif it["workable"] and it["id"] in waiting:
            it["workable"] = False
            it["needs"] = "Waiting for your yes."
    chat = [c for c in chats or [] if c.get("id") not in dropped]
    chat.sort(key=lambda c: -c["at"])
    out.sort(key=lambda it: (not it["workable"], it["at"]))
    return out + chat[:MAX_CHAT_ITEMS]


def next_item(listed: list[dict]) -> dict | None:
    return next((it for it in listed if it.get("workable")), None)


def refused_ids(log_rows: list[dict]) -> set[str]:
    return {str(r.get("item") or "") for r in log_rows or []
            if r.get("outcome") == REFUSED or r.get("held")}


def offered_ids(log_rows: list[dict]) -> set[str]:
    return {str(r.get("item") or "") for r in log_rows or []
            if r.get("outcome") == OFFERED}


def done(log_rows: list[dict], now: float, days: float = DONE_DAYS) -> list[dict]:
    """What the nightly step did lately, newest first."""
    since = now - days * 86400
    rows = [r for r in log_rows or [] if float(r.get("at") or 0) >= since]
    return sorted(rows, key=lambda r: -float(r.get("at") or 0))


def shipped(log_rows: list[dict], since: float, until: float) -> list[str]:
    """What the nightly step changed in the house between two instants,
    one line each — the weekly note's own list."""
    return [str(r.get("title") or "") for r in sorted(
        log_rows or [], key=lambda r: float(r.get("at") or 0))
        if r.get("outcome") == APPLIED and r.get("title")
        and since <= float(r.get("at") or 0) <= until]


def shipped_section(lines: list[str], name: str = "brAIn") -> str:
    """The weekly note's closing section, written in code so the list is
    exactly what happened and never the model's paraphrase of it."""
    if not lines:
        return ""
    body = "\n".join(f"- {line}" for line in lines)
    return (f"\n\n**What {name} did on its own this week**\n\n{body}\n\n"
            "Each one can be undone from History › Changes.")


__all__ = [
    "APPLIED", "CHAT_KEEP_S", "DONE_DAYS", "FAILED", "MAX_CHAT_ITEMS",
    "OFFERED", "OUTCOMES", "QUIET_S", "REFUSED", "STORE", "WHY_DENIED",
    "WHY_FAILED", "WHY_PLAN", "WORKABLE_SOURCES", "chat_item", "done",
    "drop", "items", "load", "mark_night", "next_item", "offered_ids",
    "proposal_item",
    "record", "refused_ids", "shipped", "shipped_section", "unfinished",
]
