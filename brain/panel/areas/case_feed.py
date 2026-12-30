"""Cases: one feed, three endings, and Today and History built from it."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

import answers as answers_mod
import automation_writer
import cases
import corrections
import devloop.upstream
import devloop.verify
import findings_store
import morph_bridge
import notify_router
import personality
import resident
import rule_record
import tidy
import today as today_mod
import todo_store

import areas.checks as checks_area
import areas.findings as findings_area
import areas.jobs as jobs_area
import areas.knowledge as knowledge_area
import areas.leave_out as leave_out_area
import areas.look_context as look_context_area
import areas.notify_learn as notify_learn_area
import areas.proposing as proposing_area
import areas.resident_cases as resident_cases_area
import areas.status as status_area
import areas.stop_watching as stop_watching_area
import areas.todo as todo_area
from areas.options import log_safe
from areas.common import _NAMES, _json_body
from areas.jobs import LEDGER

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Cases — one feed, three endings
# ---------------------------------------------------------------------------
#
# `cases.py` is a READ MODEL over the four stores that already exist, and
# nothing below writes a fifth. What the routes here add is the two things
# a read model cannot have: the endings, which are the server's and are
# the same six doors the four tabs already used, and the Resident's own
# numbers, which are what the feed's foot line says.
#
# **`cases.end` is synchronous and four of the six endings are not.**
# `cases.py` has to be drivable in a test with no event loop — that is the
# whole reason it holds no `async` — while `_end_finding` and its siblings
# queue a memory fact and label a capture off the loop. So a hook ANSWERS
# with the work rather than doing it: it hands back a zero-argument
# callable, `cases.end` fires exactly one of them per press as it always
# did, and the route awaits what came back. A thunk rather than a bare
# coroutine, because a refusal anywhere on the path would otherwise leave
# one un-awaited and Python would report it against the wrong line.


def _case_end_finding(key, word: str, note: str):
    """`wrong` or `ack` on a finding — the Findings tab's own ending."""
    spec = findings_area.FINDING_VERBS[word]

    async def run() -> dict:
        finding = await asyncio.to_thread(findings_store.get, int(key))
        if finding is None:
            return {"error": "no such finding", "gone": True}
        payload, fact = await findings_area._end_finding(finding, spec, note)
        payload["undo"] = findings_area._ending_undo(finding, spec, fact, payload)
        return payload
    return run


def _case_finding_todo(key):
    """*Do it* on a problem: onto the to-do list, and no memory line.

    The claim *Do it* deliberately does not make is "this is fixed" —
    pressing it is agreeing the report is real, and the fact is written
    when the chore is ticked off, which is when it becomes true. See
    `cases.py`'s own docstring; this is just the door.
    """
    async def run() -> dict:
        finding = await asyncio.to_thread(findings_store.get, int(key))
        if finding is None:
            return {"error": "no such finding", "gone": True}
        return await todo_area._move_finding_to_todo(finding)
    return run


def _case_hypothesis(key, word: str, note: str):
    """Yes or no to a guess."""
    async def run() -> dict:
        payload = await knowledge_area._answer_hypothesis(int(key), word, note)
        return payload if payload is not None else {
            "error": "that guess has already been answered"}
    return run


def _case_proposal(key, word: str, note: str):
    """Accept or decline a suggestion — write, reload, verify, settle."""
    async def run() -> dict:
        payload, status = await proposing_area._decide_proposal(int(key), word, note)
        return payload if status == 200 else {**payload, "status": status}
    return run


def _case_todo_done(key):
    """A chore ticked off, which is the moment the memory line is written."""
    async def run() -> dict:
        item = await asyncio.to_thread(todo_store.get, int(key))
        if item is None:
            return {"error": "no such item", "gone": True}
        payload = await todo_area._finish_todo(item)
        return payload if payload is not None else {"error": "no such item"}
    return run


def _case_todo_drop(key):
    """A chore's Ignore: off the list undone, and — where a finding put it
    there — the report settled as ignored, so it is not raised again.
    "Off the list and free to come back" is Snooze now (the design doc's
    capability decision 7), and the route that releases the key stays for
    the To-do app's delete."""
    async def run() -> dict:
        item = await asyncio.to_thread(todo_store.get, int(key))
        if item is None:
            return {"error": "no such item", "gone": True}
        payload = await todo_area._drop_todo(item, ignore=True)
        return payload if payload is not None else {"error": "no such item"}
    return run


CASE_HOOKS = cases.Hooks(
    end_finding=_case_end_finding,
    finding_todo=_case_finding_todo,
    hypothesis=_case_hypothesis,
    proposal=_case_proposal,
    todo_done=_case_todo_done,
    todo_drop=_case_todo_drop,
)


def _verify_checks(rows: list[dict]) -> None:
    """*Updates to check*'s lines, on its case (`verify.lines`), read
    before its presses are decided: `answers` reads them (#1944)."""
    mine = [c for c in rows if c.get("source") == devloop.verify.SOURCE
            and (c.get("origin") or {}).get("store") == "findings"]
    if not mine:
        return
    try:
        state = devloop.verify.load()
        items = devloop.upstream.all_reports()
    except Exception as exc:  # noqa: BLE001 — the card still asks as a whole
        log.debug("could not read the lines to check: %s", exc)
        return
    for case in mine:
        case["checks"] = devloop.verify.lines(
            state, int((case.get("origin") or {}).get("key") or 0), items)


def _cases_payload(now: float | None = None) -> dict:
    """The feed, and the line under it.

    `overflow` rides on each case rather than being derived in the panel:
    a hypothesis is a different store from a finding and the routes differ
    with it, so a second table of those in `app.js` would be a second thing
    to keep in step — `cases.overflow`'s own reason for handing back a
    route rather than a verb.
    """
    now = time.time() if now is None else now
    rows = [c for c in cases.list_cases(now=now) if cases.on_feed(c)]
    names: dict[str, dict] = {}
    assistant = personality.assistant_name()
    _verify_checks(rows)
    side = morph_bridge.threads()
    for case in rows:
        # What was said under a card no finding row holds (a suggestion, a
        # guess) is kept beside it (`morph._morph_turn`), so a reply nobody
        # read says so there too.
        if case["origin"]["store"] != "findings" and side.get(case["id"]):
            case["thread"] = side[case["id"]]
        if answers_mod.unread_reply(case):
            case["thread"] = answers_mod.shown_thread(case["thread"])
            if case["origin"]["store"] == "findings":
                # The stored row: a case leaves out some of what it names.
                case["serious"] = stop_watching_area._serious(
                    findings_store.get(int(case["origin"]["key"])))
        # The presses, decided once (`answers.py`) and rendered as handed:
        # `answers` is the visible row, `more` what sits behind the ⋯, and
        # `overflow` is kept whole for a caller that wants every verb.
        case["overflow"] = cases.overflow(case)
        case["answers"] = cases.answers(case)
        case["more"] = cases.more(case)
        case["situation"] = cases.situation(case)
        # Who acts, in one line, read off the primary just chosen
        # (`answers.who_acts`): "brAIn can fix this." over Go ahead, "This
        # needs you." over Add to To Do, "brAIn needs an answer." over Yes.
        case["who"] = answers_mod.who_acts(case, assistant, case["answers"])
        # Today's card: the one status chip (`answers.chip`, with the
        # Urgent rule `notify_router.is_urgent` owns), and whether "Ignore
        # all like this" can mute the producer — absent for the producers
        # that are not a rule (`cases.UNMUTABLE_SOURCES`).
        try:
            case["urgent"] = bool(notify_router.is_urgent(case))
        except Exception:  # noqa: BLE001 — a row that cannot be read is not urgent
            case["urgent"] = False
        # How soon to act, from what is at stake (#1327): read before the
        # chip, which never calls a row about food, water, heat or security
        # a tidy-up.
        case["act"] = look_context_area._act_of(case, case["urgent"])
        case["importance"] = look_context_area._importance_of(case)
        case["chip"] = answers_mod.chip(case, case["urgent"])
        # Ignore's reason chips on the Resident's own reports
        # (`answers.reason_chips`): words for the box, never a press.
        chips = answers_mod.reason_chips(case, case["urgent"])
        for press in (*case["answers"], *case["more"]):
            if chips and press.get("verb") == "wrong":
                press["chips"] = chips
        # Which heading on Needs you it is read under (`answers.group`).
        case["group"] = answers_mod.group(case, case["urgent"])
        case["mutable"] = bool(case.get("source")) and (
            case.get("source") not in cases.UNMUTABLE_SOURCES)
        # "Stop watching <it>" beside "Ignore all like this" in Ignore's
        # box: the thing, for every check, where the other is the check,
        # for every thing. Absent for safety, security and protected ones.
        try:
            case["watch_off"] = not stop_watching_area._cannot_stop_watching(case)
        except Exception:  # noqa: BLE001 — unreadable offers nothing
            case["watch_off"] = False
        # "Leave this one out" on each device of a card about several.
        case["devices"] = leave_out_area.presses(case)
        # "<It> doesn't read the room's air" (#1082): on a report that
        # judged a room's temperature by one thermometer.
        try:
            case["room_air_off"] = not stop_watching_area._cannot_mark_room_air(case)
        except Exception:  # noqa: BLE001 — unreadable offers nothing
            case["room_air_off"] = False
        # Pretty names: the entity the card is about, and every id the
        # prose mentions, so the panel can render words a person reads
        # rather than ids they translate. Only ids the last snapshot saw
        # — an id nothing knows stays an id, which is honest.
        row = _NAMES.get(case.get("entity_id") or "")
        case["entity_name"] = (row or {}).get("name") or ""
        case["area"] = (row or {}).get("area") or ""
        names.update(look_context_area._entity_names_in(
            case.get("claim"), case.get("detail"), case.get("fix"),
            *(ev.get("entity") or "" for ev in case.get("evidence") or []),
            *(a.get("label") or "" for a in case.get("actions") or [])))
        if row:
            names[case["entity_id"]] = row
    # By group (what is broken first, then questions, chores, tidy-ups),
    # urgent first inside it, then worst severity (`answers.feed_key`):
    # `sorted` is stable, so ties keep `cases._sort`'s newest-first order.
    rows.sort(key=answers_mod.feed_key)
    # Who says so and how it knows (`known_from`).
    notify_learn_area._name_producers(rows)
    # The two cards no store owns, beside the cases: `open` counts them, so
    # a listing that left them out said "open: 2" over an empty list (#660).
    try:
        today_cards = _today_payload()
    except Exception as exc:  # noqa: BLE001 — the cases are the feed's floor
        log.debug("could not read Today's own cards: %s", exc)
        today_cards = {"tidy": None, "updates": []}
    return {
        "cases": rows,
        "today": today_cards,
        "names": names,
        "open": status_area._queue_count(now),
        "ledger": LEDGER.summary(now),
        "resident": resident_cases_area._resident_diagnostics(),
        "eventbus": jobs_area.EVENT_BUS.stats() if jobs_area.EVENT_BUS else {
            "connected": False,
            "idle_reason": "the event bus has not been started"},
        "watching": len(resident.watched()),
    }


async def h_cases(request: web.Request) -> web.Response:
    def listing() -> dict:
        notify_learn_area.said_now()
        return _cases_payload()

    return web.json_response(await asyncio.to_thread(listing))


def _case_or_card(case_id: str) -> dict | None:
    """One case, or one of Today's own cards, by the id the card carries."""
    if case_id.startswith(("update:", "tidy:")):
        payload = _today_payload()
        if case_id.startswith("update:"):
            card = next((u for u in payload["updates"]
                         if u.get("key") == case_id), None)
            return {"id": case_id, "kind": "update", "card": card} if card else None
        tidy_card = payload.get("tidy")
        if tidy_card and tidy_card.get("key") == case_id:
            return {"id": case_id, "kind": "tidy", "card": tidy_card}
        return None
    case = cases.get(case_id)
    return {"id": case_id, "kind": case.get("kind"), "case": case} if case else None


async def h_case_get(request: web.Request) -> web.Response:
    """One card by its id, whole — a case, or an update or tidy card Today
    draws without a store (#660: an update card's id answered 404 here, so
    the full text could be read nowhere)."""
    case_id = request.match_info["id"]
    found = await asyncio.to_thread(_case_or_card, case_id)
    if found is None:
        raise checks_area._gone(case_id)
    return web.json_response(found)


async def h_case_opened(request: web.Request) -> web.Response:
    """A card's Details were opened; `_note_panel_answer` does the rest."""
    return web.json_response({"ok": True})


async def h_case_verb(request: web.Request) -> web.Response:
    """One of the three endings, on one case.

    404 for a case that is not there and 409 for one that cannot take this
    verb — which `cases.end` answers with the same None for, because from
    its side both are "this press changed nothing". The distinction is
    made here, once, by asking whether the case exists at all.
    """
    case_id = request.match_info["id"]
    verb = request.match_info["verb"]
    if verb not in cases.VERBS:
        raise web.HTTPNotFound(text="no such ending")
    body = await _json_body(request)
    note = str(body.get("note") or "").strip()[:findings_store.MAX_NOTE]
    now = time.time()

    case = await asyncio.to_thread(cases.get, case_id, now)
    if case is None:
        raise checks_area._gone(case_id)
    findings_area._refuse_persons_answer(case)
    ended = await asyncio.to_thread(
        cases.end, case_id, verb, note, hooks=CASE_HOOKS, now=now)
    if ended is None:
        raise web.HTTPConflict(
            text=f"a {case['kind']} case in {case['status']} cannot be "
                 f"answered with {verb}")

    work = ended.pop("result", None)
    outcome = await work() if callable(work) else None
    if isinstance(outcome, dict) and outcome.get("gone"):
        # The row went between the read above and the hook's own read.
        raise checks_area._gone(case_id)
    if isinstance(outcome, dict) and outcome.get("error"):
        # The hook refused in its own words — a proposal Home Assistant
        # would not load, a row somebody answered from a phone a second
        # ago. Said as it was said rather than flattened into a 404, which
        # is `cases.end`'s own note about `result`.
        raise web.HTTPConflict(text=str(outcome["error"]))
    # The answer carries every list the press moved, in one read: the
    # hook's own payload first (a finding ending answers with the findings
    # tab's list and the to-do counts, a proposal with the proposals), the
    # feed over it, the ending over that. The panel paints from what it
    # is handed, and a feed that arrived without the findings list it is
    # rendered beside left the row that had just been moved to be drawn
    # off the STALE list — as an old-style card with different buttons,
    # under the case that had just gone. Two lists, one press, one read.
    payload = {**(outcome if isinstance(outcome, dict) else {}),
               **await asyncio.to_thread(_cases_payload, now), **ended}
    # The token the finding routes already hand back, where the ending had
    # one. `not_now` has none on purpose: it took nothing away, and the
    # card says when it comes back.
    if isinstance(outcome, dict) and outcome.get("undo"):
        payload["undo"] = outcome["undo"]
    if case_id.startswith("t:"):
        # A snoozed chore leaves the To-do app now, not at the next tick.
        await asyncio.to_thread(todo_store.publish_state, True)
    log.info("case %s: %s", log_safe(case_id), log_safe(verb))
    return web.json_response(payload)


async def h_case_wake(request: web.Request) -> web.Response:
    """History's Restore on a Snoozed row: the case back in the queue now."""
    case_id = request.match_info["id"]
    woken = await asyncio.to_thread(cases.wake, case_id)
    if woken is None:
        raise web.HTTPNotFound(text="no such case")
    if case_id.startswith("t:"):
        await asyncio.to_thread(todo_store.publish_state, True)
    payload = await asyncio.to_thread(_cases_payload)
    payload.update(woken)
    return web.json_response(payload)


def _history_payload(now: float | None = None) -> dict:
    """Today's History drawer (`today.history`), from the stores that hold
    each kind of hidden thing. Never raises: a store that could not be
    read is a filter with fewer rows, and the reason is logged."""
    now = time.time() if now is None else now

    def safe(fn, default):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            log.debug("history: a store could not be read: %s", exc)
            return default

    listing = safe(findings_store.listing, {"findings": [], "settled": []})
    todos = safe(todo_store.listing, {"items": [], "done": []})
    tidy_data = safe(tidy.load, {"batches": []})
    # Each answer said by what the household was shown (#1463).
    settled = [{**e, "headline": findings_store.settled_title(e)}
               for e in (listing.get("settled") or [])]
    # And each finished chore by what To Do called it (#2958).
    todo_done = [{**i, "headline": findings_store.todo_item_text(i)}
                 for i in (todos.get("done") or [])]
    return today_mod.history(
        findings=listing.get("findings") or [],
        settled=settled,
        muted=safe(findings_area._muted_rows, []),
        snoozed_cases=safe(lambda: cases.list_cases(
            "snoozed", kinds=cases.KINDS, stores=cases.STORES, now=now), []),
        todo_done=todo_done,
        tidy_batches=safe(lambda: tidy.undoable(
            tidy_data.get("batches") or [], now), []),
        hidden_rows=safe(lambda: today_mod.hidden(now), {}),
        now=now, stand_down=safe(_count_stands_down, None),
        records=safe(lambda: {str(r.get("source") or ""): r for r in
                              findings_store.scorecard()}, {}))


def _count_stands_down():
    """Whether Wrongs alone may stand a check down for one thing — what
    History reads before it says one was (`today._stood_down`): never a
    safety or security check, a safety device or a protected thing
    (`House.answered_off`'s floor)."""
    protected = automation_writer.protected_patterns()

    def may(source: str, eid: str) -> bool:
        if not rule_record.quietable(source):
            return False
        return not corrections.never_covered(
            eid, source.removeprefix("check:"), protected=protected,
            device_classes=findings_area._device_family(eid)[1])
    return may


async def h_history(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_history_payload))


async def h_history_clear(request: web.Request) -> web.Response:
    """Delete rows from History. A record somebody cannot prune is a pile;
    deleting changes no decision (`today.clear`), so it needs no undo."""
    body = await _json_body(request)
    items = (body or {}).get("items")
    if not isinstance(items, list) or not items or len(items) > 500:
        raise web.HTTPBadRequest(text="items must be a list of 1–500 rows")
    n = await asyncio.to_thread(today_mod.clear, items)
    payload = await asyncio.to_thread(_history_payload)
    payload["deleted"] = n
    return web.json_response(payload)


def _who_for(verb: str, situation: str = "", name: str = "") -> dict:
    """The who-acts line for a card the panel draws without a case — a
    finding still waiting for its first look, a guess, a suggestion, the
    tidy table, an assessed update — from the primary press that card
    leads with. One derivation (`answers.who_line`) for every card on
    Needs you, so a sentence can never sit over a button it disagrees
    with."""
    who = answers_mod.WHO_OF_VERB.get(verb, "")
    return {"who": who, "press": "",
            "line": answers_mod.who_line(
                who, name or personality.assistant_name(), situation),
            "restates": answers_mod.restates_heading(who, situation)}


def _installable(update: dict) -> bool:
    """Whether brAIn says go: a verdict it checked as safe tonight. Every
    update card offers Update now; this decides only whether it leads."""
    advice = update.get("advice") or {}
    return advice.get("verdict") == "safe_tonight" and bool(advice.get("checked"))


def _today_payload() -> dict:
    """Today's two cards no store owns, in the shape the panel renders."""
    cards = status_area._today_cards()
    tidy_card = cards["tidy"]
    name = personality.assistant_name()
    # A checked "safe tonight" leads with Update now, which installs it on
    # the press (`h_upgrades_install`); anything else leads with Add to To
    # Do, because a Wait or a Can't tell is the person's to decide, and
    # carries Update now beside it for when they have decided (#2119).
    updates = [{**u, "routine": status_area._routine_update(u), "who": _who_for(
        "apply" if _installable(u) else "todo", name=name)}
               for u in cards["updates"]]
    out: dict = {"tidy": None, "updates": updates}
    if tidy_card:
        proposal = tidy_card["proposal"]
        out["tidy"] = {"key": tidy_card["key"],
                       "rows": proposal.get("rows") or [],
                       "refused": proposal.get("refused") or [],
                       "areas": proposal.get("areas") or [],
                       "at": int(proposal.get("at") or 0),
                       "undo_days": tidy.UNDO_DAYS,
                       "who": _who_for("apply", name=name)}
    return out


async def h_today(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_today_payload))


async def h_today_hide(request: web.Request) -> web.Response:
    """Snooze or Ignore on a Today card no store owns (`today.hide`)."""
    body = await _json_body(request)
    key = str((body or {}).get("key") or "")
    how = str((body or {}).get("how") or "")
    title = str((body or {}).get("title") or "")
    row = await asyncio.to_thread(today_mod.hide, key, how, title)
    if row is None:
        raise web.HTTPBadRequest(text="that is not a card Today can hide")
    payload = await asyncio.to_thread(_today_payload)
    payload["hidden"] = row
    payload["open"] = await asyncio.to_thread(status_area._queue_count)
    if how == "snoozed":
        payload["snoozed_until"] = row["until"]
    return web.json_response(payload)


async def h_today_restore(request: web.Request) -> web.Response:
    body = await _json_body(request)
    key = str((body or {}).get("key") or "")
    ok = await asyncio.to_thread(today_mod.restore, key)
    if not ok:
        raise web.HTTPNotFound(text="nothing hidden under that")
    payload = await asyncio.to_thread(_today_payload)
    payload["open"] = await asyncio.to_thread(status_area._queue_count)
    return web.json_response(payload)


def routes(app: web.Application) -> None:
    # The feed. One object over the four stores, and three endings on it.
    app.router.add_get("/api/cases", h_cases)
    app.router.add_get("/api/case/{id}", h_case_get)
    # Before the verb route, which would answer `wake` as an unknown ending.
    app.router.add_post("/api/case/{id}/wake", h_case_wake)
    app.router.add_post("/api/case/{id}/opened", h_case_opened)
    app.router.add_post("/api/case/{id}/{verb}", h_case_verb)
    app.router.add_get("/api/history", h_history)
    app.router.add_post("/api/history/clear", h_history_clear)
    app.router.add_get("/api/today", h_today)
    app.router.add_post("/api/today/hide", h_today_hide)
    app.router.add_post("/api/today/restore", h_today_restore)
