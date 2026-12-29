"""Learning from what a person swipes away: scores, mute offers, and putting one back."""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from aiohttp import web

import baselines
import budget_lane
import cases
import checks
import decision_trail
import deliveries
import facts_store
import findings_store
import house_rules
import house_ui
import house_words
import known_from
import mute_offer
import mutes
import notify_learn
import numfmt
import past_answers
import people
import personality
import plain_words
import rule_record
import schedule_store
import self_care
import settings_store
import triage
import user_categories
from checks._util import (
    STAND_DOWN_MEASURED, STAND_DOWN_SILENT, record_stand_down,
)

import areas.cards as cards_area
import areas.closed_text as closed_text_area
import areas.dispatch as dispatch_area
import areas.findings as findings_area
import areas.look_context as look_context_area
import areas.signals_in as signals_in_area
import areas.status as status_area
import areas.undo as undo_area
import areas.voice as voice_area
from areas.common import _NAMES, _beat, _local_now, _read_shared_memory
from areas.jobs import CHECKS_STATE

log = logging.getLogger("brain")


def _deliveries_note_requests(requests: list[dict]) -> int:
    """A button on a notification answered a finding: that is the
    message's outcome. Only `via: notification` — a tick in the To-do app
    is an answer to the row, not to any message."""
    noted = 0
    for req in requests or []:
        if not isinstance(req, dict) or req.get("kind"):
            continue
        if req.get("via") != "notification":
            continue
        try:
            if deliveries.note_answer(req["ts"], req.get("action") or "",
                                      via="notification"):
                noted += 1
        except Exception as exc:  # noqa: BLE001
            log.debug("could not record an answered notification: %s", exc)
    return noted


def _scorecard() -> list[dict]:
    """`findings_store.scorecard`, with a check named by its own title.

    The ledger records the title a row was filed under, and for a check
    that is often nothing, so the row fell back to its id — and
    `check:auto.conflict` is what the Findings tab and the bug report
    then printed — or it was the GROUP's title, and three rows reading
    "Device check" are three things nobody can tell apart. The catalog's
    own title is the one a person recognises (`_muted_rows`' rule)."""
    rows = findings_store.scorecard()
    try:
        muted = set(settings_store.muted())
    except Exception:  # noqa: BLE001 — a verdict word, never the read
        muted = set()
    for row in rows:
        src = str(row.get("source") or "")
        if src.startswith("check:"):
            spec = checks.get_check(src[len("check:"):]) or {}
            if spec.get("title"):
                row["title"] = str(spec["title"])
        elif src.startswith(user_categories.ID_PREFIX):
            # A card the homeowner made is named by the card, never by
            # its id ("user-1789499215" is what the scorecard printed).
            try:
                cat = cards_area.resolve_category(src) or {}
            except Exception:  # noqa: BLE001
                cat = {}
            if cat.get("title"):
                row["title"] = str(cat["title"])
        _score_words(row, src in muted)
    return rows


def _name_producers(rows) -> None:
    """Stamp `source_name` on every row brAIn filed: who says so and how it
    knows, in the words Home Assistant is sent (`known_from.of`)."""
    assistant = personality.assistant_name()
    for row in rows or []:
        said = known_from.of(row, assistant) if isinstance(row, dict) else ""
        if said:
            row["source_name"] = said


def _score_words(row: dict, muted: bool) -> dict:
    """What ⚙ › Diagnostics prints for one scorecard row, worded once
    (`plain_words`): the rule's name, its count in words and a verdict.
    The id stays on `source` for whoever is debugging."""
    confirmed = int(row.get("confirmed") or 0)
    wrong = int(row.get("wrong") or 0)
    row["name"] = plain_words.producer_name(row.get("source") or "",
                                            row.get("title") or "")
    row["count_words"] = plain_words.score_words(confirmed, wrong)
    row["record_words"] = plain_words.record_words(wrong, confirmed + wrong)
    row["muted"] = bool(muted)
    row["verdict"] = plain_words.verdict(confirmed, wrong, muted)
    # brAIn's own reports and the safety lane are not rules: no Ignore.
    row["mutable"] = (row.get("source") or "") not in cases.UNMUTABLE_SOURCES
    # The household's record standing brAIn's own reports down, said where
    # the record is shown (`rule_record.resident_stand_down`).
    source = str(row.get("source") or "")
    if rule_record.resident_stand_down([row], time.time()):
        row["held_back"] = rule_record.resident_stand_down_words(row)
    elif not muted and source.startswith("check:"):
        # A house check is held back by `House.stand_down`, which is looser
        # than `holds` for some checks (a measured-only record, a silenced
        # one): its line comes from that same decision (#1477).
        check_id = source[len("check:"):]
        stood = record_stand_down(check_id, row, time.time())
        if stood and check_id in (STAND_DOWN_MEASURED | STAND_DOWN_SILENT):
            reason = str(stood.get("reason") or "")
            row["held_back"] = reason[:1].upper() + reason[1:] + "."
        elif stood:
            row["held_back"] = rule_record.held_words(row)
            row["held_by_record"] = True
    elif not muted and rule_record.holds(row):
        # Every rule held back by its own record says so here, not only
        # brAIn's own reports (#1477): the same arithmetic `triage.gate`
        # reads.
        row["held_back"] = rule_record.held_words(row)
        row["held_by_record"] = True
    # `held_by_record`: the hold is `held_words`' one rule, the same for
    # every rule it holds, so the panel says it once above the list rather
    # than under each row (#1868); any other hold says its own reason.
    # The household's say over the hold (1577): Let it report on a held
    # rule, and the line that says a lifted one is reporting at their word.
    row["can_lift"] = bool(row.get("held_back")) and rule_record.quietable(
        source) and not muted
    if rule_record.lifted(row) and not muted:
        row["lifted_words"] = ("You let this rule report again. Marking "
                               "another of its reports wrong holds it back "
                               "again.")
    return row


def _check_titles(last) -> dict:
    """{check id: its catalog title} for the checks a pass skipped or
    raised in — the ones the fault list names."""
    if not isinstance(last, dict):
        return {}
    out = {}
    for key in ("skipped", "errors"):
        for cid in (last.get(key) or {}):
            try:
                spec = checks.get_check(str(cid)) or {}
            except Exception:  # noqa: BLE001
                spec = {}
            if spec.get("title"):
                out[str(cid)] = str(spec["title"])
    return out


def _mute_questions() -> list[dict]:
    """The questions about stopping a rule, or hearing from one again, that
    nobody has answered yet: the snoozed ones too, which are still waiting."""
    return [f for f in findings_store.list_all()
            if f.get("source") == mute_offer.SOURCE
            and f.get("status") in findings_store.LIVE_STATUSES]


def _mute_offers_open() -> list[str]:
    """The producers a mute suggestion is waiting about on the queue right
    now, so ⚙ › Diagnostics can point at that question rather than word
    the same record a second time."""
    try:
        state = mute_offer.load()
        live = _mute_questions()
    except Exception:  # noqa: BLE001 — a pointer, never the read
        return []
    out = []
    for finding in live:
        source = mute_offer.source_for_finding(state, finding)
        if source and source not in out:
            out.append(source)
    return out


def _producer_titles(folded: list[dict]) -> dict[str, str]:
    """What each producer in the ledger is called, for a question's words:
    a check's own title, never the group's, `_muted_rows`' rule."""
    out: dict[str, str] = {}
    for d in folded or []:
        for src in d.get("sources") or []:
            if src in out:
                continue
            title = ""
            if src.startswith("check:"):
                spec = checks.get_check(src[len("check:"):]) or {}
                title = str(spec.get("title") or "")
            out[src] = title or src
    return out


async def _notify_learn_pass(now: float) -> list[dict]:
    """File this week's questions, if the ledger earns any. Returns them.

    Deterministic and spends nothing, so no gate: it reads the ledger and
    files at most `notify_learn.MAX_PER_PASS` question cases.
    """
    folded = await asyncio.to_thread(deliveries.fold, now)
    dispatch_area.NOTIFY_LEARN_STATE["last_at"] = int(now)
    if folded is None:
        dispatch_area.NOTIFY_LEARN_STATE["last_error"] = "the delivery ledger could not be read"
        return []
    dispatch_area.NOTIFY_LEARN_STATE["last_error"] = ""
    # A question nobody answered in a week leaves the list the way a
    # Resident case does — no memory line, no ledger entry — and may be
    # asked again after `RE_ASK_DAYS`, never sooner.
    await asyncio.to_thread(findings_store.expire_cases, now,
                            (notify_learn.SOURCE,))
    state = await asyncio.to_thread(notify_learn.load)
    live = {int(f.get("ts") or 0)
            for f in await asyncio.to_thread(findings_store.list_all)
            if f.get("source") == notify_learn.SOURCE}
    planned = notify_learn.plan(
        folded, state, now, live, dispatch_area._dispatch_names(), _producer_titles(folded),
        muted=notify_learn.SOURCE in settings_store.muted())
    filed: list[dict] = []
    for item in planned:
        row = await asyncio.to_thread(findings_store.add_case, item["row"],
                                      when=now)
        if row:
            notify_learn.record_asked(state, item["key"], int(row["ts"]),
                                      item["clause"], item["subject"], now)
            filed.append(row)
    if filed:
        await asyncio.to_thread(notify_learn.save, state)
        log.info("asked about %d kind(s) of notification the household keeps "
                 "dismissing", len(filed))
    dispatch_area.NOTIFY_LEARN_STATE["filed"] += len(filed)
    dispatch_area.NOTIFY_LEARN_STATE["last_filed"] = [r.get("claim") or "" for r in filed]
    return filed


MUTE_OFFER_STATE: dict = {"last_at": 0, "filed": 0, "last_error": ""}
MUTE_OFFER_KEY = "mute_offer_last"
# When the newest damaged file brAIn has said was moved out of the way.
DAMAGED_FILES_KEY = "damaged_files_said"
MUTE_OFFER_EVERY_S = 6 * 60 * 60


async def _mute_offer_pass(now: float) -> list[dict]:
    """File a question for each producer the scorecard says is wrong about
    this house. Deterministic, free, no gate (`_notify_learn_pass`'s rule);
    it mutes NOTHING — a Yes does, on a press. And the other way round, one
    question about a mute given long ago that is still hiding reports
    (`_long_mutes_pass`)."""
    MUTE_OFFER_STATE["last_at"] = int(now)
    await asyncio.to_thread(findings_store.expire_cases, now,
                            (mute_offer.SOURCE,))
    # Named as every other screen names it: a check by what it reports, never
    # by its group.
    card = await asyncio.to_thread(_scorecard)
    state = await asyncio.to_thread(mute_offer.load)
    live = {int(f.get("ts") or 0)
            for f in await asyncio.to_thread(_mute_questions)}
    planned = await asyncio.to_thread(
        mute_offer.plan, card, state, now, live, set(settings_store.muted()),
        cases.UNMUTABLE_SOURCES, past_answers.newest_wrong)
    filed: list[dict] = []
    for item in planned:
        if (state.get(item["source"]) or {}).get("answer") == "declined":
            # Asked again because the record got much worse (`mute_offer.due`):
            # the question is the same sentence, and the No to it would
            # otherwise hold it back for good.
            await asyncio.to_thread(
                findings_store.unsettle,
                findings_store.normalize(item["row"]["text"]))
        row = await asyncio.to_thread(findings_store.add_case, item["row"],
                                      when=now)
        if row:
            mute_offer.record_asked(state, item["source"], int(row["ts"]),
                                    item["wrong"], item["total"], now,
                                    text=str(row.get("text") or ""))
            filed.append(row)
    if filed:
        await asyncio.to_thread(mute_offer.save, state)
        log.info("offered to stop %d rule(s) the household keeps marking "
                 "wrong", len(filed))
    filed += await _long_mutes_pass(now)
    MUTE_OFFER_STATE["filed"] += len(filed)
    return filed


def _would_bring_back(source: str, rec: dict, now: float) -> list[dict] | None:
    """The cards a Yes would file: what the rule's last run was kept from
    filing, through the door those rows would come in by, with an unusual
    reading as it reads now. None when nobody can say: the rule's last run is
    not one since the add-on started, or it held too many to keep."""
    if source.startswith("check:"):
        last = CHECKS_STATE["last"] or {}
        if source[len("check:"):] not in (last.get("ran") or ()):
            return None
        if float(rec.get("last_held") or 0) < float(last.get("started_at") or 0):
            return []
    rows = mutes.standing(source)
    if not rows:
        return None
    rows = [r for r in triage.gate(rows, muted=set(), held={})
            if not r.get("to_notes")]
    cards = findings_store.add_many(rows, dry=True) if rows else []
    if source != READINGS:
        return cards
    at = float(rec.get("last_held") or now)
    return [c for c in (_as_it_reads(c, at, now) for c in cards) if c]


# The one rule whose cards are a reading against its usual, so one that can be
# read again off the states the bus keeps current.
READINGS = "check:base.unusual"


def _as_it_reads(card: dict, at: float, now: float) -> dict | None:
    """An unusual-reading card said with what its sensors read now, less the
    ones back in their usual range, or None when none is left. A sensor with
    no reading now keeps the last one, with its day."""
    from checks import _unusual, baseline as base  # noqa: PLC0415
    was = {ev.get("entity"): str(ev.get("value") or "")
           for ev in card.get("evidence") or () if isinstance(ev, dict)}
    things, left = mutes.things_of(card), []
    bucket = baselines.hour_of_week(now, baselines.house_timezone()[0])
    for eid in things:
        value, own = signals_in_area._reading_now(eid), signals_in_area._bands(now).get(eid)
        if value is None or not isinstance(own, dict) or own.get("by_state"):
            # Not read, or judged by what its machine was doing then.
            if was.get(eid):
                left.append((eid, f"{was[eid]}, on {numfmt.day(at, now=now)}"))
            continue
        band, in_band = signals_in_area._band_units(eid, own)
        value, unit = in_band(value), str(band.get("unit") or "")
        found = baselines.deviation(value, band, bucket)
        if found and budget_lane._unusual_bar(value, band, bucket, unit) \
                and abs(value - found["median"]) >= base.min_move(unit):
            left.append((eid, _unusual.compared(found, unit)))
    if not left:
        return None if was else card
    first = _NAMES.get(left[0][0]) or {}
    if len(things) > 1:
        said = _unusual.together(
            str(first.get("device_name") or ""),
            [(_unusual.called(_NAMES.get(e) or {}, alone=False), s)
             for e, s in left])
    else:
        name = _unusual.called(first) if first.get("name") \
            else house_words.source_name(left[0][0], _NAMES)
        said = f"{name} reads {left[0][1]}"
    return {**card, "headline": said, "detail": "",
            "items": [e for e, _s in left] if len(things) > 1 else [],
            "entity_id": left[0][0],
            "evidence": [{"entity": e, "value": s, "when": ""}
                         for e, s in left]}


def _silenced(source: str, things: list[str], now: float) -> tuple[dict, list]:
    """``({entity: "silenced"}, the rest that may be often off)`` among these:
    never one whose news is never left out (`Closed.floored`)."""
    closed = closed_text_area.closed_now(now, muted=())
    check = source.removeprefix("check:")
    quiet, ask = {}, []
    for eid in things:
        if closed.floored(eid, check):
            continue
        if any(eid in m["things"] and (
                m["whole"] or m["check"].removeprefix("check:") == check)
                for m in closed.matters if m["entities"]):
            quiet[eid] = "silenced"
        else:
            ask.append(eid)
    return quiet, ask


async def _long_mutes_pass(now: float) -> list[dict]:
    """Ask, once each, whether a long mute that is hiding reports is still
    wanted (`mutes.due`). One at a time: the next is asked when the last has
    been answered or has gone. A snoozed one is still waiting. A mute whose
    reports are all about things the household silenced, or that are often
    off, is not asked about, and is looked at again on the next pass."""
    def due() -> list[tuple[str, dict]]:
        if any(mutes.asked_about(f) for f in _mute_questions()):
            return []
        # Never a rule this house mostly marked wrong: turned back on, it
        # brings more of what was already refused.
        wrong = {r.get("source") for r in _scorecard()
                 if rule_record.mostly_wrong(r)}
        return [(s, r) for s, r in undo_area._mute_records().items()
                if s not in cases.UNMUTABLE_SOURCES and s not in wrong
                and mutes.due(r, now)]

    for source, rec in await asyncio.to_thread(due):
        cards = await asyncio.to_thread(_would_bring_back, source, rec, now)
        things = list(dict.fromkeys(
            e for c in cards for e in mutes.things_of(c)))
        if not cards:
            continue
        quiet, ask = await asyncio.to_thread(_silenced, source, things, now)
        for i in range(0, len(ask), 30):
            history = await look_context_area._recent_history(
                ask[i:i + 30], mutes.OFF_WINDOW_H, now)
            if history is None:
                break                   # could not look: asked another time
            quiet.update({e: "often off" for e, series in history.items()
                          if mutes.often_off(series, now)})
        else:
            row = await asyncio.to_thread(
                _ask_long_mute, source, rec, now, cards, quiet)
            if row:
                return [row]
    return []


def _long_question(source: str, rec: dict, now: float, cards: list[dict],
                   quiet: dict) -> dict | None:
    """`mutes.question` in this house's names."""
    from checks import _unusual  # noqa: PLC0415
    grouped = {e for c in cards for e in c.get("items") or ()}

    def called(eid: str) -> str:
        row = _NAMES.get(eid) or {}
        if source == READINGS and eid not in grouped and row.get("name"):
            # What is measured, not the device alone: "Backup" is no size.
            return _unusual.called(row)
        return str(row.get("device_name") or row.get("name")
                   or house_words.source_name(eid, _NAMES))

    names = {m["source"]: m["title"] for m in findings_area._muted_rows()}
    return mutes.question(names.get(source) or source, rec, now, cards,
                          called=called, quiet=quiet,
                          wrong=past_answers.newest_wrong(source))


@findings_store._mutates
def _reword(ts: int, claim: str, detail: str) -> bool:
    """Say a question on the list again in these words, where they moved."""
    items = findings_store._load()
    row = next((f for f in items if int(f.get("ts") or 0) == ts), None)
    if row is None or (row.get("claim"), row.get("detail")) == (claim, detail):
        return False
    row.update(claim=claim, detail=detail)
    findings_store._write(items)
    return True


def refresh_long_mute(now: float) -> bool:
    """The question about an old mute, as things stand now: before it is
    shown (`GET /api/cases`, `GET /api/findings`) and on the checks loop.
    Its words follow what the rule is holding back, and one with nothing
    left to ask about closes, with the reason on the trail. Reads memory and
    small files only. Whether anything changed."""
    row = source = None
    for f in _mute_questions():
        source = mutes.asked_about(f)
        if source:
            row = f
            break
    if row is None or row.get("status") not in findings_store.CLEARABLE:
        return False
    rec = undo_area._mute_records().get(source)
    card = next((r for r in _scorecard() if r.get("source") == source), None)
    if not rec:
        return False
    why = ""
    if rule_record.mostly_wrong(card):
        why = "most of this rule\u2019s reports here were marked wrong"
    else:
        cards = _would_bring_back(source, rec, now)
        if cards is None:
            return False
        quiet = {**((rec.get("asked") or {}).get("quiet") or {}),
                 **_silenced(source, list(dict.fromkeys(
                     e for c in cards for e in mutes.things_of(c))), now)[0]}
        asked = _long_question(source, rec, now, cards, quiet) if cards else None
        if asked:
            return _reword(int(row["ts"]), asked["claim"], asked["detail"])
        why = ("nothing it asked about is unusual any more"
               if source == READINGS else
               "the rule holds nothing back any more")
    if not findings_store.remove(int(row["ts"])):
        return False
    mutes.question_over(source, now)
    decision_trail.note("usual" if source == READINGS else "transient", "",
                        f"brAIn closed its question by itself: {why}",
                        check=source.removeprefix("check:"),
                        text=str(row.get("text") or ""), source=source, now=now)
    return True


def said_now() -> None:
    """`refresh_long_mute` for a page about to be drawn, which is drawn
    whatever happens here."""
    try:
        refresh_long_mute(time.time())
    except Exception as exc:  # noqa: BLE001
        log.warning("could not read the question about an old mute again: %s",
                    exc)


def _ask_long_mute(source: str, rec: dict, now: float, cards: list[dict],
                   quiet: dict) -> dict | None:
    asked = _long_question(source, rec, now, cards, quiet)
    if asked is None:
        return None
    # An answer about an earlier mute of the same rule is not one about
    # this mute, and the question is the same sentence.
    findings_store.unsettle(findings_store.normalize(asked["text"]))
    row = findings_store.add_case(
        {**asked, "source": mute_offer.SOURCE,
         "source_title": mute_offer.SOURCE_TITLE}, when=now)
    # Noted either way: a question the list turned away is not asked
    # again every six hours.
    mutes.note_asked(source, int((row or {}).get("ts") or 0),
                     str((row or {}).get("text") or ""), now, quiet)
    return row


def _lift_hold(source: str) -> dict | None:
    """A Yes to hearing from a rule again is Let it report too: held by its
    record (`rule_record.holds`), it would bring nothing back. For the
    Undo, ``{"was": the Wrong count of an earlier lift, or None}`` when it
    lifted one."""
    row = next((r for r in findings_store.scorecard()
                if r.get("source") == source), None)
    if not (rule_record.holds(row) or rule_record.unconfirmed(row)):
        return None
    lifted = settings_store.holds_lifted()
    settings_store.save({"holds_lifted": {
        **lifted, source: int(row.get("wrong") or 0)}})
    return {"was": lifted.get(source)}


async def _end_long_mute(source: str, finding: dict, spec: dict,
                         note: str) -> tuple[dict, str]:
    """Yes lets the rule report again; No keeps the mute, and it is not asked
    about again. The offer to mute it waits for its record to get much worse,
    or the next pass would ask the opposite of what was just answered."""
    accept = spec.get("label") == "accepted"

    def settle() -> dict:
        findings_store.settle_and_clear(finding["ts"], spec["kind"], note=note,
                                        said_by=status_area._note_by())
        if accept:
            undo_area._unmute_source(source)
            wrong = next((int(r.get("wrong") or 0)
                          for r in findings_store.scorecard()
                          if r.get("source") == source), 0)
            state = mute_offer.load()
            state[source] = {**(state.get(source) or {}), "answer": "declined",
                             "hold_lifted": _lift_hold(source),
                             "wrong": wrong, "answered_at": int(time.time())}
            mute_offer.save(state)
        return findings_area._findings_payload()

    return await asyncio.to_thread(settle), ""


async def _end_mute_offer(finding: dict, spec: dict,
                          note: str) -> tuple[dict, str]:
    """Yes mutes the producer (the scorecard button's own `_mute_source`);
    No is remembered with the record it was declined at. Neither writes a
    memory line: a mute is about the RULE and not about the house."""
    kept = await asyncio.to_thread(mutes.asked_about, finding)
    if kept:
        return await _end_long_mute(kept, finding, spec, note)
    state = await asyncio.to_thread(mute_offer.load)
    source = mute_offer.source_for_finding(state, finding)
    accept = spec.get("label") == "accepted"
    if accept and source:
        undo_area._refuse_unmutable(source)

    def settle() -> dict:
        if accept and source:
            undo_area._mute_source(source, note, asked_by_brain=True)
        findings_store.settle_and_clear(finding["ts"], spec["kind"], note=note,
                                        said_by=status_area._note_by())
        return findings_area._findings_payload()

    payload = await asyncio.to_thread(settle)
    if source:
        rec = dict(state.get(source) or {})
        rec["answer"] = "accepted" if accept else "declined"
        rec["answered_at"] = int(time.time())
        state[source] = rec
        await asyncio.to_thread(mute_offer.save, state)
    return payload, ""


async def _end_self_care(finding: dict, spec: dict,
                         note: str) -> tuple[dict, str]:
    """Yes takes the out-of-date line out of brAIn's instructions
    (`self_care.correct`), or stores the voice the household chose and
    changes the lines naming the old one (1534); No leaves it. No memory
    line either way."""
    said = ""
    voice = str((finding.get("self_edit") or {}).get("voice") or "")
    if spec.get("label") == "accepted":
        try:
            done = await asyncio.to_thread(self_care.correct, finding)
            log.info("self-care: %s an instruction line",
                     "took out" if done else "found no longer")
            if voice:
                # What the chat and the terminal read, rewritten now, and
                # the owner told in one line what changed.
                await asyncio.to_thread(voice_area._write_terminal_prompt)
                now_voice = personality.identity().get("voice") or ""
                if now_voice.lower() == voice.lower():
                    said = (f"Done — {personality.assistant_name()} speaks "
                            f"with {voice} now, in the chat and the "
                            "terminal too")
                    await asyncio.to_thread(_voice_mismatch_closed)
        except (OSError, ValueError) as exc:
            log.warning("could not correct brAIn's instructions: %s", exc)

    def settle() -> dict:
        findings_store.settle_and_clear(finding["ts"], spec["kind"], note=note,
                                        said_by=status_area._note_by())
        return findings_area._findings_payload()

    payload = await asyncio.to_thread(settle)
    if said:
        payload["said"] = said
    return payload, ""


def _voice_in_memory() -> str:
    """The voice brAIn's memory says the household chose, or "": the newest
    remembered fact that says so outright (`personality.voice_named`, the
    reader growth notes already go through), else memory.md when every
    line there that says so names the same one. Never raises."""
    try:
        rows = sorted((r for r in facts_store._load()
                       if not str(r.get("predicate") or "").startswith(
                           facts_store.EXCEPTION_PREFIX)),
                      key=lambda r: float(r.get("ts") or 0), reverse=True)
        for row in rows:
            said = personality.voice_named(row.get("text"))
            if said:
                return said
        named = {personality.voice_named(line)
                 for line in _read_shared_memory().splitlines()} - {""}
        return named.pop() if len(named) == 1 else ""
    except Exception as exc:  # noqa: BLE001 — unread asks nothing
        log.debug("could not read memory for brAIn's voice: %s", exc)
        return ""


def _voice_choice_pass() -> int:
    """brAIn's memory records the household choosing a voice while the
    stored voice is another (1534): ask ONE question whose Yes makes it the
    voice (`self_care.choice_question`). A No is the settled ledger's, and
    the same question is not asked again. Once the stored voice is the
    chosen one and no file names a replaced voice, a row about brAIn's
    voice is over and closes by itself. How many questions were filed."""
    who = personality.identity()
    stored = str(who.get("voice") or "")
    chosen = _voice_in_memory()
    if not personality.enabled() or not chosen:
        return 0
    if stored.lower() == chosen.lower():
        _voice_mismatch_closed()
        return 0
    try:
        return 1 if findings_store.add_case(
            self_care.choice_question(chosen, stored)) else 0
    except Exception as exc:  # noqa: BLE001
        log.debug("could not ask about brAIn's voice: %s", exc)
        return 0


def _name_damaged_files(now: float | None = None) -> int:
    """Say once, on a card, that a file of brAIn's own was damaged and where
    it is kept (`atomic_write.write_store`). Read off the folders, so one
    another process moved, or this one just before it stopped, is said too;
    the newest one said is the stamp. Never raises; how many were filed."""
    try:
        since = schedule_store.get(DAMAGED_FILES_KEY)
        found = self_care.damaged_files(
            [Path(p).parent for p in (
                settings_store.SETTINGS_FILE, findings_store.FINDINGS_FILE,
                facts_store.FACTS_FILE, personality.STORE, people.STORE)],
            since)
        for when, copy in found:
            findings_store.add_case(self_care.damaged_row(
                copy, numfmt.day(when, _local_now(when).tzinfo)))
        if found:
            schedule_store.set(DAMAGED_FILES_KEY, found[-1][0])
        return len(found)
    except Exception as exc:  # noqa: BLE001 — never the tick it rides
        log.warning("could not say that a file was damaged: %s", exc)
        return 0


def _disagreement_pass() -> int:
    """A line of brAIn's instruction overrides or its persona that disagrees
    with what the household chose (its name, its voice, a house rule's cap):
    ONE finding naming each file and line (`self_care.disagreement_row`),
    with the typed edit where there is one. Held while a question about
    brAIn's own files is already open, so the same line is never asked
    twice. Never raises; how many were filed."""
    try:
        # A leftover change to the page is not a line of those files.
        page = set(house_ui.named().values())
        if any(r.get("source") == self_care.SOURCE
               and not r.get("informational") and r.get("ts") not in page
               and r.get("status") in ("open", "held", "triaging", "needs_you")
               for r in findings_store.list_all()):
            return 0
        row = self_care.disagreement_row(self_care.disagreements(
            house_rules.load().get("rules") or []))
        return 1 if row and findings_store.add_case(row) else 0
    except Exception as exc:  # noqa: BLE001
        log.debug("could not compare brAIn's files with the house's "
                  "choices: %s", exc)
        return 0


def _voice_mismatch_closed() -> int:
    """Close the rows about brAIn's voice once nothing disagrees with the
    stored one: the voice is stored and no line of brAIn's own files names
    a voice it replaced (`self_care.voice_conflicts`). A model's row whose
    words are about brAIn's voice (`house_words.about_self` and its voice
    sentence) leaves the list as a resolved row does (no ledger, no memory
    line), with a line on the decision trail. How many closed."""
    voice = str(personality.identity().get("voice") or "")
    if not voice or self_care.voice_conflicts(voice):
        return 0
    closed = 0
    for row in findings_store.list_all():
        source = str(row.get("source") or "")
        if (row.get("status") not in ("open", "held", "triaging", "needs_you")
                or not findings_store._model_written(source)):
            continue
        words = " ".join(str(row.get(k) or "") for k in ("text", "claim"))
        if not (house_words.about_self(words)
                and house_words._VOICE_SENTENCE.search(words)):
            continue
        if findings_store.remove(int(row.get("ts") or 0)):
            closed += 1
            decision_trail.note(
                "explained", "", f"brAIn speaks with {voice} now, as the "
                "household chose, so this was over", check=source,
                source=source, text=str(row.get("text") or ""))
    return closed


def _mute_offer_undo(entry: dict) -> None:
    """Undo of a Yes unmutes; of either answer, forgets the answer."""
    finding = (entry or {}).get("finding") or {}
    if finding.get("source") != mute_offer.SOURCE:
        return
    try:
        kept = mutes.asked_about(finding)
        if kept:
            # The other question: a Yes let the rule report again, so its
            # Undo is the mute as it was, date and all. A No changed nothing.
            current = settings_store.load().get("muted_sources") or []
            if kept not in current:
                settings_store.save({"muted_sources": [*current, kept]})
                mutes.put_back(kept)
                findings_store.clear_source(kept)
                hold = (mute_offer.load().get(kept) or {}).get("hold_lifted")
                if hold:
                    lifted = settings_store.holds_lifted()
                    lifted.pop(kept, None)
                    if hold["was"] is not None:
                        lifted[kept] = hold["was"]
                    settings_store.save({"holds_lifted": lifted})
            return
        state = mute_offer.load()
        source = mute_offer.source_for_finding(state, finding)
        rec = dict(state.get(source) or {})
        if rec.get("answer") == "accepted":
            undo_area._unmute_source(source)
        if source and rec:
            rec["answer"] = ""
            rec.pop("answered_at", None)
            state[source] = rec
            mute_offer.save(state)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not undo a mute suggestion: %s", exc)


async def _notify_learn_loop():
    """Once a week, whenever the add-on is up for it. The stamp is on disk
    (`schedule_store`), because a restart is not a new week."""
    await asyncio.sleep(dispatch_area.NOTIFY_LEARN_FIRST_DELAY_S)
    while True:
        _beat("notify_learn")
        try:
            now = time.time()
            last = schedule_store.get(dispatch_area.NOTIFY_LEARN_KEY)
            if now - last >= notify_learn.EVERY_S:
                schedule_store.set(dispatch_area.NOTIFY_LEARN_KEY, now)
                await _notify_learn_pass(now)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop outlives a pass
            dispatch_area.NOTIFY_LEARN_STATE["last_error"] = str(exc)[:200]
            log.warning("notification suggestions pass failed: %s", exc)
        await asyncio.sleep(dispatch_area.NOTIFY_LEARN_POLL_S)


async def _end_notify_suggestion(finding: dict, spec: dict,
                                 note: str) -> tuple[dict, str]:
    """Yes or No to "move these to the morning list?".

    Yes appends the question's clause to the household's sentence —
    shown on its own line in ⚙, removable there, and taken back by the
    toast's Undo with the card. No is remembered so the subject is not
    asked again. Neither writes a memory line: a preference about
    notifications is the sentence's, and memory is facts about the house.
    The list of clauses is capped and a full one REFUSES the Yes before
    anything is settled (`todo_store`'s rule), because the room would be
    made by dropping a clause somebody else agreed to.
    """
    state = await asyncio.to_thread(notify_learn.load)
    key = notify_learn.key_for_finding(state, finding)
    rec = dict(state.get(key) or {})
    accept = spec.get("label") == "accepted"
    if accept and rec.get("clause"):
        learned = list(settings_store.load().get("notify_policy_learned") or [])
        if not any(c.get("clause") == rec["clause"] for c in learned):
            if len(learned) >= settings_store.NOTIFY_LEARNED_MAX:
                raise web.HTTPConflict(
                    text="Your notification sentence already carries "
                         f"{settings_store.NOTIFY_LEARNED_MAX} learned lines — "
                         "remove one in ⚙ Settings first.")
            learned.append({"clause": rec["clause"],
                            "subject": rec.get("subject") or "",
                            "at": int(time.time())})
            await asyncio.to_thread(settings_store.save,
                                    {"notify_policy_learned": learned})

    def settle() -> dict:
        findings_store.settle_and_clear(finding["ts"], spec["kind"], note=note,
                                        said_by=status_area._note_by())
        return findings_area._findings_payload()

    payload = await asyncio.to_thread(settle)
    if key:
        rec["answer"] = "accepted" if accept else "declined"
        rec["answered_at"] = int(time.time())
        state[key] = rec
        await asyncio.to_thread(notify_learn.save, state)
    payload["notify_policy"] = {
        k: settings_store.load().get(k) for k in settings_store.NOTIFY_POLICY_KEYS}
    return payload, ""


def _notify_learn_undo(entry: dict) -> None:
    """Undo of a Yes takes its clause back; of either answer, the answer.
    Best effort, `_record_exception`'s rule: an undo must not fail on it."""
    finding = (entry or {}).get("finding") or {}
    if finding.get("source") != notify_learn.SOURCE:
        return
    try:
        state = notify_learn.load()
        key = notify_learn.key_for_finding(state, finding)
        rec = dict(state.get(key) or {})
        if rec.get("answer") == "accepted" and rec.get("clause"):
            learned = [c for c in settings_store.load().get(
                "notify_policy_learned") or []
                if c.get("clause") != rec["clause"]]
            settings_store.save({"notify_policy_learned": learned})
        if key and rec:
            rec["answer"] = ""
            rec.pop("answered_at", None)
            state[key] = rec
            notify_learn.save(state)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not undo a notification suggestion: %s", exc)
