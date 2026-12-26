"""A reply typed on a card that brAIn stopped before answering: kept, and
read again once by itself.

The person's words are on the card before anything reads them, and their turn
says how far the reading got (`card_thread.YOU_MARKS`). `doing` is written to
disk before brAIn does the first thing a reply asked for, so its absence is
how brAIn knows that nothing was done and the words can be read again. One
reading by itself (`tries`, written before it starts), and only of words a
signed-in person typed, on a card that stands as it did when they were typed,
once brAIn can work. Everything else waits for a press of Try again: what was
asked for may already be done, and only the person can say.

Each reply is read alone, under its own time and its own marks. One still
waiting when somebody writes again is left for Try again, because the newer
words may take it back. One card's replies are read one at a time, whichever
door they came by.

A second reading is `morph._answer_reply` like the first, so what the words
ask for meets the same gates.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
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
from areas.common import _json_body
from areas.options import log_safe

log = logging.getLogger("brain")

# Words that act on the house are not acted on by themselves later than this
# after they were typed: "turn it off" an hour ago is not "turn it off".
ACT_WITHIN_S = 15 * 60
# The cases a reply is being read on now, or waits its turn to be; the turn
# each takes; and the pass that reads kept ones.
READING: dict[str, int] = {}
_TURNS: dict[str, asyncio.Lock] = {}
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


def _their_own(person: bool | None) -> bool:
    """Whether a signed-in person typed these: at brAIn's page, or where Home
    Assistant says so on the request it wrote (``person``). Read again later,
    they are taken as a person's, so anything else is not."""
    request = status_area._PRESSED_BY.get()
    if request is None:
        return person is True
    return ownership.from_ingress(request) \
        and status_area._note_by() == note_author.PERSON


def _notice(turn: dict, text: str, waits: bool = False) -> dict:
    return {"who": "brain", "text": text, "at": int(time.time()),
            "unread": True, "waiting": waits, "ref": turn.get("ref") or ""}


def begin(case_id: str, case: dict, text: str, via: str,
          person: bool | None = None) -> dict:
    """Put a reply on its card, and return its turn. One still waiting to be
    read is left for Try again."""
    turn = {"who": "you", "text": text, "at": int(time.time()), "via": via,
            "on": _stands(case), "own": _their_own(person),
            "ref": secrets.token_hex(6)}
    _edit(case_id, lambda turns: [
        *(t | {"waiting": False, "text": answers_mod.OVER_SAID}
          if t.get("waiting") else t for t in turns), turn])
    return turn


def doing(case_id: str, ref: str) -> None:
    """brAIn is about to do what a reply asked: from here on it is not read
    again by itself."""
    _edit(case_id, lambda turns: [
        t | {"doing": True} if t["who"] == "you" and t.get("ref") == ref else t
        for t in turns])


def set_aside(case_id: str, ref: str = "") -> str:
    """Say on the card what becomes of a reply that was not answered (the
    newest, with no ``ref``), and return it. Never raises."""
    said = answers_mod.AGAIN_SAID

    def tell(turns: list) -> list:
        nonlocal said
        at = card_thread.find_said(turns, ref)
        if at < 0 or card_thread.answer_to(turns, at) >= 0 and ref:
            return turns
        turn, newest = turns[at], card_thread.find_said(turns) == at
        # A turn with no `on` is from before these marks: nobody knows.
        partly = turn.get("doing") or turn.get("partly") or not turn.get("on")
        waits = bool(newest and turn.get("own") and not partly
                     and not turn.get("tries"))
        said = (answers_mod.PARTLY_SAID if partly else
                answers_mod.KEPT_SAID if waits else
                answers_mod.AGAIN_SAID if newest else answers_mod.OVER_SAID)
        put = len(turns) if newest else at + 1
        return [*turns[:put], _notice(turn, said, waits), *turns[put:]]

    try:
        if cases.get(case_id):
            _edit(case_id, tell)
    except Exception as exc:  # noqa: BLE001 — a start never fails on this
        log.warning("could not mark a reply that was not answered: %s", exc)
    return said


def _threads() -> dict[str, list[dict]]:
    """Every conversation kept on a card."""
    return {**morph_bridge.threads(), **{
        f"f:{r['ts']}": r["thread"]
        for r in findings_store.list_all() if r.get("thread")}}


def after_restart() -> int:
    """Every reply no turn of brAIn's answers was cut short by a restart. How
    many were set aside; never raises."""
    cut = 0
    try:
        for cid, turns in _threads().items():
            for i, turn in enumerate(turns):
                if turn.get("who") == "you" and (
                        turn.get("ref") or i == len(turns) - 1) \
                        and card_thread.answer_to(turns, i) < 0:
                    set_aside(cid, turn.get("ref") or "")
                    cut += 1
    except Exception as exc:  # noqa: BLE001 — a start never fails on this
        log.warning("could not look for replies cut short: %s", exc)
    return cut


def can_work() -> bool:
    """Whether a reply would be read now: signed in, no usage limit in force."""
    return time.time() >= float(schedule_area.RATE_LIMIT_STATE.get("until") or 0) \
        and not interpret.gate("panel", has_auth=bool(engine.get_auth()),
                               auto_enabled=True, budget_ok=True)


async def _claim(case_id: str) -> None:
    """Take a card for one reading, after any other on it (`_release` gives it
    back). On a free card it is taken before anything is awaited, so nobody
    who asks whether it is free can come in between."""
    READING[case_id] = READING.get(case_id, 0) + 1
    try:
        await _TURNS.setdefault(case_id, asyncio.Lock()).acquire()
    except BaseException:
        _leave(case_id)
        raise


def _release(case_id: str) -> None:
    _TURNS[case_id].release()
    _leave(case_id)


def _leave(case_id: str) -> None:
    READING[case_id] -= 1
    if not READING[case_id]:
        del READING[case_id]
        _TURNS.pop(case_id, None)


async def read(case_id: str, turn: dict) -> dict | None:
    """Read a reply just put on its card, when the card is free."""
    try:
        await _claim(case_id)
    except asyncio.CancelledError:
        await asyncio.to_thread(set_aside, case_id, turn["ref"])
        raise
    return await _read_claimed(case_id, turn)


async def _read_claimed(case_id: str, turn: dict,
                        by_itself: bool = False) -> dict | None:
    """Read a reply already on a card that was claimed for it, and answer it
    or set it aside; the card is free again after. None when the card went."""
    ref = turn["ref"]
    try:
        # As the card stands now: the reply before may have changed it.
        case = await asyncio.to_thread(cases.get, case_id)
        if case is None:
            return None
        split = cases.split_id(case_id)
        finding = await asyncio.to_thread(findings_store.get, split[1]) \
            if split and split[0] == "findings" else None
        moved = turn.get("on") != _stands(case)
        if by_itself and moved:
            raise Unanswered("the card has changed since")
        return await morph_area._answer_reply(
            case_id, case, finding, turn["text"], turn.get("via") or "panel",
            ref, moved=moved, late=by_itself
            and time.time() - turn["at"] > ACT_WITHIN_S)
    except Unanswered as exc:
        log.info("case %s: a reply was not answered (%s)", log_safe(case_id), exc)
        say = await asyncio.to_thread(set_aside, case_id, ref)
        return {"say": say, "routes": [], "read": False}
    except (Exception, asyncio.CancelledError):
        await asyncio.to_thread(set_aside, case_id, ref)
        raise
    finally:
        _release(case_id)


async def _take(case_id: str, ref: str, by_itself: bool = False) -> dict | None:
    """Claim a card and take a kept reply off it to read (`_again`): in that
    order, or one typed in between would be read first. The claim is kept
    only with a turn to read."""
    turn = None
    await _claim(case_id)
    try:
        turn = await asyncio.to_thread(_again, case_id, ref, by_itself)
    finally:
        if turn is None:
            _release(case_id)
    return turn


def _again(case_id: str, ref: str = "", by_itself: bool = False) -> dict | None:
    """Take a reply that was not answered for one more reading: its notice
    goes, it moves to the end of the conversation, and that it was read again
    is on disk before it is. None when it is not there to take."""
    took: list[dict] = []

    def take(turns: list) -> list:
        at = card_thread.find_said(turns, ref)
        under = card_thread.answer_to(turns, at)
        if under < 0 or not answers_mod._not_read(turns[under]) \
                or (by_itself and not turns[under].get("waiting")):
            return turns
        was = turns[at]
        # That it may be partly done stays true, however often it is read.
        partly = was.get("doing") or was.get("partly") or not was.get("on")
        took.append({**was, "doing": False, "partly": bool(partly),
                     "tries": True, "ref": was.get("ref") or secrets.token_hex(6)})
        return [*(t for i, t in enumerate(turns) if i not in (at, under)), took[0]]

    # Only once it is on disk: words not marked as read again would be again.
    kept = _edit(case_id, take)
    return took[0] if took and kept else None


async def _read_waiting(case_id: str, ref: str) -> None:
    """One kept reply, read again by itself."""
    turn = await _take(case_id, ref, True)
    if turn is not None:
        log.info("case %s: reading a kept reply again", log_safe(case_id))
        await _read_claimed(case_id, turn, by_itself=True)


def _waiting() -> list[tuple[str, str]]:
    """The replies to read again by themselves: each one's case and name. An
    older one sent again by a press may stand after it."""
    return [(cid, t["ref"]) for cid, turns in _threads().items()
            for t in turns if t.get("waiting") and t.get("ref")]


async def _pass() -> None:
    for case_id, ref in await asyncio.to_thread(_waiting):
        # Asked before each: the one before may have met the usage limit.
        if not can_work():
            return
        if case_id not in READING:
            try:
                await _read_waiting(case_id, ref)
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
    ref = (await _json_body(request)).get("ref")
    ref = ref[:16] if isinstance(ref, str) else ""
    case = await asyncio.to_thread(cases.get, case_id)
    if case is None:
        raise checks_area._gone(case_id)
    # The words may be a Yes, and whoever presses is who gives it.
    findings_area._refuse_persons_answer(
        case, findings_area.FINDING_VERBS["confirm"])
    if not morph_feed_area.free_to_read(case_id):
        raise web.HTTPConflict(text="brAIn is still answering your last reply")
    turn = await _take(case_id, ref)
    if turn is None:
        raise web.HTTPConflict(text="there is no reply here waiting for an answer")
    morph_feed_area.start_reading(case_id, turn["text"], lambda: _read_claimed(
        case_id, {**turn, "via": "panel"}))
    log.info("case %s: a kept reply sent again", log_safe(case_id))
    return web.json_response({"started": True, "case": case_id})


def routes(app: web.Application) -> None:
    app.router.add_post("/api/case/{id}/respond/again", h_try_again)
