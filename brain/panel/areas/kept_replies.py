"""A reply typed on a card that brAIn stopped before answering: kept, and
read again once by itself.

The person's words are on the card before anything reads them, and their turn
says how far the reading got (`card_thread.YOU_MARKS`). `doing` is written to
disk before brAIn does the first thing a reply asked for, so its absence is
how brAIn knows that nothing was done and the words can be read again. One
reading by itself (`tries`, written before it starts), and only of a person's
own words, on a card that stands as it did when they were typed, once brAIn
can work. Everything else waits for a press of Try again: what was asked for
may already be done, and only the person can say.

A second reading is `morph._answer_reply` like the first, so what the words
ask for meets the same gates.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time

from aiohttp import web

import answers as answers_mod
import card_thread
import cases
import engine
import findings_store
import interpret
import morph_bridge
import note_author
import ownership

import areas.checks as checks_area
import areas.findings as findings_area
import areas.morph as morph_area
import areas.morph_feed as morph_feed_area
import areas.schedule as schedule_area
import areas.status as status_area
from areas.options import log_safe

log = logging.getLogger("brain")

# Words that act on the house are not acted on by themselves later than this
# after they were typed: "turn it off" an hour ago is not "turn it off".
ACT_WITHIN_S = 15 * 60
# The cases a reply is being read on now, and the pass that reads kept ones.
READING: dict[str, int] = {}
_PASS: set = set()


class Unanswered(Exception):
    """The reading ended with nothing done and nothing to say."""


def _edit(case_id: str, change) -> list | None:
    """Rewrite the conversation on a case, where it is kept (`_morph_turn`)."""
    split = cases.split_id(case_id)
    if split and split[0] == "findings":
        return findings_store.edit_thread(split[1], change)
    morph_area._morph_dirty()
    return morph_bridge.edit_side_thread(case_id, change,
                                         findings_store.clean_thread)


def said_last(case_id: str) -> str:
    """What a card says under a reply this process holds no result for."""
    turn = (answers_mod.shown_thread(_thread(case_id)) or [{}])[-1]
    return turn["text"] if turn.get("unread") else answers_mod.AGAIN_SAID


def _thread(case_id: str) -> list[dict]:
    split = cases.split_id(case_id)
    if split and split[0] == "findings":
        row = findings_store.get(split[1]) or {}
        return list(row.get("thread") or [])
    return list(morph_bridge.threads().get(case_id) or [])


def _stands(case: dict) -> str:
    """How a card stands, as one short word: a "yes" typed under a problem
    must not become the Apply of a plan that arrived since."""
    held = json.dumps([case.get("status"), cases.situation(case),
                       case.get("plan")], sort_keys=True, default=str)
    return hashlib.sha256(held.encode()).hexdigest()[:12]


def _their_own() -> bool:
    """Whether the words came by a door only a person has: the page, or a
    phone or dashboard (`status._only_a_person`). Read again later, they are
    taken as a person's."""
    request = status_area._PRESSED_BY.get()
    return request is None or (ownership.from_ingress(request)
                               and status_area._note_by() == note_author.PERSON)


def begin(case_id: str, case: dict, text: str, via: str) -> str:
    """Put a reply on its card, and return the words to read: these, after
    any still waiting to be read, which they overtake."""
    turn = {"who": "you", "text": text, "at": int(time.time()), "via": via,
            "on": _stands(case), "own": _their_own()}

    def put(turns: list) -> list:
        if turns and turns[-1].get("waiting"):
            at = card_thread.last_said(turns)
            turns = [t | {"kept": True} if i == at else t
                     for i, t in enumerate(turns[:-1])]
        return [*turns, turn]

    turns = _edit(case_id, put) or []
    at = card_thread.last_said(turns, text)
    return card_thread.words_at(turns, at) if at >= 0 else text


def doing(case_id: str, text: str) -> None:
    """brAIn is about to do what a reply asked: from here on it is not read
    again by itself."""
    def mark(turns: list) -> list:
        at = card_thread.last_said(turns, text)
        return [t | {"doing": True} if i == at else t
                for i, t in enumerate(turns)]
    _edit(case_id, mark)


def set_aside(case_id: str, text: str = "") -> str:
    """Say on the card what becomes of a reply that was not answered, and
    return it. Never raises."""
    said = answers_mod.AGAIN_SAID

    def tell(turns: list) -> list:
        nonlocal said
        at = card_thread.last_said(turns, text)
        if at < 0:
            return turns
        waits = turns[at].get("own") and not (turns[at].get("doing")
                                              or turns[at].get("tries"))
        # A turn with no `on` is from before these marks: nobody knows.
        partly = turns[at].get("doing") or not (turns[at].get("on")
                                                or turns[at].get("tries"))
        said = (answers_mod.KEPT_SAID if waits else
                answers_mod.PARTLY_SAID if partly else answers_mod.AGAIN_SAID)
        return [*turns, {"who": "brain", "text": said, "at": int(time.time()),
                         "unread": True, "waiting": bool(waits)}]

    try:
        if cases.get(case_id):
            _edit(case_id, tell)
    except Exception as exc:  # noqa: BLE001 — a start never fails on this
        log.warning("could not mark a reply that was not answered: %s", exc)
    return said


def after_restart() -> int:
    """Every conversation that ends on the person's words was cut short by a
    restart. How many were set aside; never raises."""
    try:
        held = {**morph_bridge.threads(), **{
            f"f:{r['ts']}": r.get("thread")
            for r in findings_store.list_all() if r.get("thread")}}
        cut = [cid for cid, turns in held.items()
               if turns and turns[-1].get("who") == "you"]
        for cid in cut:
            set_aside(cid)
        return len(cut)
    except Exception as exc:  # noqa: BLE001 — a start never fails on this
        log.warning("could not look for replies cut short: %s", exc)
        return 0


def can_work() -> bool:
    """Whether a reply would be read now: signed in, no usage limit in force."""
    return time.time() >= float(schedule_area.RATE_LIMIT_STATE.get("until") or 0) \
        and not interpret.gate("panel", has_auth=bool(engine.get_auth()),
                               auto_enabled=True, budget_ok=True)


async def read(case_id: str, case: dict, words: str, text: str, via: str,
               late: bool = False) -> dict:
    """Read a reply already on its card (``text``; ``words`` with what it
    overtook) and answer it, or set it aside."""
    split = cases.split_id(case_id)
    finding = await asyncio.to_thread(findings_store.get, split[1]) \
        if split and split[0] == "findings" else None
    READING[case_id] = READING.get(case_id, 0) + 1
    try:
        return await morph_area._answer_reply(case_id, case, finding, words,
                                              via, text, late)
    except Unanswered as exc:
        log.info("case %s: a reply was not answered (%s)", log_safe(case_id), exc)
        say = await asyncio.to_thread(set_aside, case_id, text)
        return {"say": say, "routes": [], "read": False}
    except (Exception, asyncio.CancelledError):
        await asyncio.to_thread(set_aside, case_id, text)
        raise
    finally:
        READING[case_id] -= 1
        if not READING[case_id]:
            del READING[case_id]


def _again(case_id: str) -> tuple[str, dict] | None:
    """Take the reply at the end of a card for one more reading: the notice
    under it goes, and that it was read again is on disk before it is."""
    took: list = []

    def take(turns: list) -> list:
        at = card_thread.last_said(turns)
        after = turns[at + 1:]
        if at < 0 or not any(answers_mod._not_read(t) for t in after):
            return turns
        turn = {k: v for k, v in turns[at].items() if k != "doing"} | {"tries": True}
        took.append((card_thread.words_at(turns, at), turn))
        return [*turns[:at], turn,
                *(t for t in after if not answers_mod._not_read(t))]

    _edit(case_id, take)
    return took[0] if took else None


async def _read_waiting(case_id: str) -> None:
    """One kept reply, read again by itself, or left for Try again where the
    card has moved on since."""
    case = await asyncio.to_thread(cases.get, case_id)
    if case is None:
        return
    took = await asyncio.to_thread(_again, case_id)
    if took is None:
        return
    words, turn = took
    if turn.get("on") != _stands(case):
        await asyncio.to_thread(set_aside, case_id, turn["text"])
        return
    log.info("case %s: reading a kept reply again", log_safe(case_id))
    await read(case_id, case, words, turn["text"], turn.get("via") or "panel",
               late=time.time() - turn["at"] > ACT_WITHIN_S)


def _waiting() -> list[str]:
    """The cases with a reply to read again by itself."""
    held = {**morph_bridge.threads(), **{
        f"f:{r['ts']}": r.get("thread")
        for r in findings_store.list_all() if r.get("thread")}}
    return [cid for cid, turns in held.items() if cid not in READING
            and any(t.get("waiting")
                    for t in turns[card_thread.last_said(turns) + 1:])]


async def _pass() -> None:
    for case_id in await asyncio.to_thread(_waiting):
        # Asked before each: the one before may have met the usage limit.
        if not can_work():
            return
        if case_id not in READING:
            try:
                await _read_waiting(case_id)
            except Exception as exc:  # noqa: BLE001 — set aside already
                log.warning("a kept reply could not be answered: %s", exc)


def tick() -> None:
    """Start reading what is kept, off the scheduler, one at a time."""
    if _PASS or not can_work():
        return
    task = asyncio.get_running_loop().create_task(_pass())
    _PASS.add(task)
    task.add_done_callback(_PASS.discard)


async def h_try_again(request: web.Request) -> web.Response:
    """Try again under a reply that was not answered: the saved words are
    sent once more, as `morph_feed.h_case_respond` sent them."""
    case_id = request.match_info["id"]
    case = await asyncio.to_thread(cases.get, case_id)
    if case is None:
        raise checks_area._gone(case_id)
    # The words may be a Yes, and whoever presses is who gives it.
    findings_area._refuse_persons_answer(
        case, findings_area.FINDING_VERBS["confirm"])
    if not morph_feed_area.free_to_read(case_id):
        raise web.HTTPConflict(text="brAIn is still answering your last reply")
    took = await asyncio.to_thread(_again, case_id)
    if took is None:
        raise web.HTTPConflict(text="there is no reply here waiting for an answer")
    words, turn = took
    morph_feed_area.start_reading(
        case_id, words, lambda: read(case_id, case, words, turn["text"], "panel"))
    log.info("case %s: a kept reply sent again", log_safe(case_id))
    return web.json_response({"started": True, "case": case_id})


def routes(app: web.Application) -> None:
    app.router.add_post("/api/case/{id}/respond/again", h_try_again)
