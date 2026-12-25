"""The development loop's house half: its tick, verdicts, walks and streams."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import tempfile
import time
from pathlib import Path

from aiohttp import web

import atomic_write
import capture
import chat_session
import devloop.after
import devloop.canary
import devloop.corpus
import devloop.github
import devloop.own_screens
import devloop.screen_targets
import devloop.screens
import devloop.siblings
import devloop.streams
import devloop.upstream
import devloop.verify
import engine
import findings_store
import house_ui
import interventions
import note_author
import occasions
import outcomes
import presence
import proposals
import reports
import run_queue
import self_care
import settings_store
import textclip
import undo_store

import areas.case_feed as case_feed_area
import areas.checks as checks_area
import areas.devloop_api as devloop_api_area
import areas.diagnostics as diagnostics_area
import areas.findings as findings_area
import areas.insights as insights_area
import areas.outcomes as outcomes_area
import areas.resident_look as resident_look_area
import areas.status as status_area
import areas.web as web_area
from areas.options import ANALYST_MAX_TURNS, TIMEOUT_S, eff_model
from areas.common import _NAMES, _beat, _claude, _json_body, _record_usage
from areas.jobs import (
    CHECKS_FIRST_DELAY_S, CHECKS_STATE, CHECKS_TICK_S, _integration_versions,
)

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# The development loop — switched on in ⚙ › Features (off by default), its
# repository, token and streams in ⚙ › Developer
# ---------------------------------------------------------------------------
#
# Everything here answers about one opt-in feature (`devloop/`, and
# `brain/DEVLOOP.md` for what it is). The token is accepted and never
# handed back: GET says whether one is set, and nothing else.

# How often a start's first checks pass is looked for (it takes minutes), and
# how often at most: one that never ends is itself worth a report.
FIRST_CHECKS_POLL_S = 30
FIRST_CHECKS_POLLS = 120


async def _devloop_loop() -> None:
    """The development loop's own round. A pass takes pictures or looks
    through apps for an hour and more, so nothing else may wait on it: it
    stood in the house checks' loop, and those stood still behind it."""
    await asyncio.sleep(CHECKS_FIRST_DELAY_S)
    # What it files is read off the last checks pass, so a start's first one
    # goes first, where there is one (an interval of 0 makes none).
    for _ in range(FIRST_CHECKS_POLLS):
        if CHECKS_STATE["last"] or checks_area.eff_checks_interval_hours() <= 0:
            break
        await asyncio.sleep(FIRST_CHECKS_POLL_S)
    _beat("devloop")
    while True:
        try:
            await _devloop_tick()
        except Exception as exc:  # noqa: BLE001 — never let this kill the loop
            log.warning("devloop: a pass failed: %s", exc)
        _beat("devloop")
        await asyncio.sleep(CHECKS_TICK_S)


async def _devloop_tick(force: bool = False) -> dict:
    """Run whichever streams are due, then send what is ready.

    Called on each round of `_devloop_loop`; each stream's own schedule
    decides whether it is owed (`upstream.due_streams`). ``force`` runs every
    switched-on stream that costs nothing, plus the Claude-run ones the day's
    cap still allows — the Run button. Off is checked at call time, so
    switching it off stops the next tick. One pass at a time: a Run pressed
    during one is told so. Each step beats, so health counts a step that
    stands still and never a pass that is only long.
    """
    if not await asyncio.to_thread(devloop.enabled):
        return {"skipped": "off"}
    if devloop.upstream.STATE["running"]:
        return {"skipped": "a pass is already running"}
    devloop.upstream.STATE["running"] = True
    ran: dict = {}
    try:
        await asyncio.to_thread(devloop.upstream.note_cut_short, "screens")
        if force:
            settings = await asyncio.to_thread(devloop.load_settings)
            due = [k for k, on in settings["streams"].items()
                   if on and k != "look"]
        else:
            due = await asyncio.to_thread(devloop.upstream.due_streams)
        payload = None
        for stream in due:
            if payload is None:
                payload = await asyncio.to_thread(diagnostics_area._diagnostics_payload)
            ran[stream] = await _devloop_stream(stream, payload, pressed=force)
            _beat("devloop")
        sent = await asyncio.to_thread(devloop.upstream.send_due)
        _beat("devloop")
        # After the send, so the verdicts it read back are what decides
        # whether a fix has landed and is worth asking about.
        asked = await _devloop_verify_pass()
        # A fixed screen, photographed again once its fix is here (plan 3.4).
        after = await _devloop_after_pass()
        await asyncio.to_thread(_stand_in_pass)
        return {"ran": ran, "sent": sent, "asked": asked, "after": after}
    finally:
        devloop.upstream.STATE["running"] = False


def _stand_in_pass() -> int:
    """Suggest, once per report, taking a change to brAIn's page out when
    the fix it stood in for is here (`self_care.stand_in_row`), and close
    the suggestion once its marks are gone. Never raises; how many filed."""
    try:
        named = house_ui.named()
        marked = house_ui.stands_in_for() if named else {}
        for row in findings_store.list_all() if named else ():
            mine = [n for n, ts in named.items() if ts == row.get("ts")]
            if (mine and not any(n in marked for n in mine)
                    and row.get("status") in ("open", "held", "triaging", "needs_you")):
                findings_store.remove(row["ts"])
        due = [r for n, r in web_area._house_stand_ins().items() if n not in named]
        if not due:
            return 0
        row = findings_store.add_case(self_care.stand_in_row(due))
        ts = int((row or {}).get("ts") or 0)
        house_ui.save_named({**named, **{r["n"]: ts for r in due}})
        return 1 if row else 0
    except Exception as exc:  # noqa: BLE001 — a suggestion, not the loop
        log.warning("devloop: could not suggest removing a page change: %s", exc)
        return 0


async def _devloop_verify_pass(now: float | None = None) -> int:
    """Ask the owner, once per fix, whether a request of theirs the cloud
    closed as fixed works on this house now that the release is installed
    (`devloop/verify.py`). Every such fix is ONE line on ONE item,
    *Updates to check* (#1944): a release that lands while the item is up
    adds its lines to it, and a question filed one release at a time
    before the item existed has its open lines moved onto it. Files
    through `findings_store.add_case` like every question brAIn asks;
    deterministic and free, so no gate. Returns the lines added."""
    now = time.time() if now is None else now
    # First, withdraw what an update made moot, so every line still on the
    # screen is about a fix that is still the fix (`verify.moot`).
    await _devloop_verify_settle(now)
    try:
        data = await asyncio.to_thread(devloop.upstream._load)
        filed = devloop.upstream.all_reports(data)
        state = await asyncio.to_thread(devloop.verify.load)
        mine = [f for f in await asyncio.to_thread(findings_store.list_all)
                if f.get("source") == devloop.verify.SOURCE]
        live = {int(f.get("ts") or 0) for f in mine}
        rows = [f for f in mine if f.get("status") in findings_store.LIVE_STATUSES]
        # brAIn's RUNNING release: a fix in the integration is not live
        # until Home Assistant restarts onto it, and asking before then is
        # a question nobody can answer (#535).
        running = devloop.verify.live_version(
            str(data.get("version") or ""),
            await asyncio.to_thread(_integration_versions))
        due = devloop.verify.due_lines(filed, running, state, live,
                                       data.get("products"))
        host = next((r for r in rows if devloop.verify.is_row(r)), None)
        older = [r for r in rows if not devloop.verify.is_row(r)]
        # What an older row still has open is worded and worth asking: the
        # pass above withdrew the rest.
        moving = [fp for row in older
                  for fp in devloop.verify.fps_for_finding(state, row)
                  if not (state.get(fp) or {}).get("answer")]
        if not due and not moving and not older:
            return 0
        if host is None and (due or moving):
            first = due[0][1] if due else state[moving[0]]
            host = await asyncio.to_thread(
                findings_store.add_case,
                devloop.verify.row_for([first], now), when=now)
            if not host:
                return 0
        for entry, words in due:
            devloop.verify.record_asked(
                state, entry["fp"], int(host["ts"]), str(entry["fixed_in"]),
                now, text=str(host.get("text") or ""), words=words)
        for fp in moving:
            devloop.verify.move_line(state, fp, int(host["ts"]))
        await asyncio.to_thread(devloop.verify.save, state)
        for row in older:
            await asyncio.to_thread(
                findings_store.settle_and_clear, row["ts"], "not_applicable",
                note="Moved onto Updates to check", said_by=note_author.BRAIN)
        if due:
            log.info("devloop: %d change(s) added to Updates to check", len(due))
        return len(due)
    except Exception as exc:  # noqa: BLE001 — a question, not the loop
        log.warning("devloop: could not ask about a fix: %s", exc)
        return 0


def _house_aliases(names: dict):
    """The map that hides this house's names, with ``names`` in it. Blocking:
    a house has thousands."""
    aliases = devloop.upstream.Aliases.load()
    aliases.learn(names)
    return aliases


async def _devloop_after_pass() -> int:
    """Photograph each fixed screen report once its fix is installed and
    post the picture on its issue (`devloop/after.py`). Redacted and guarded
    as the Screens stream is; nothing waits on the owner. Never raises."""
    try:
        if not devloop.screens.find_browser():
            return 0
        data = await asyncio.to_thread(devloop.upstream._load)
        state = await asyncio.to_thread(devloop.after.load)
        filed = devloop.upstream.all_reports(data)
        version = str(data.get("version") or "")
        if not devloop.after.due(filed, version, data.get("products"), state):
            return 0
        token = await asyncio.to_thread(devloop.read_token)
        repo = (await asyncio.to_thread(devloop.load_settings))["repo"]
        ok, _why = await asyncio.to_thread(devloop.github.check_repo, token, repo)
        if not ok:
            return 0
        import aiohttp

        import ha_data
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states", timeout=60)
        if not isinstance(states, list):
            return 0  # what could not be looked up could not be blanked
        confidential = devloop.screens.confidential_strings(
            states, await asyncio.to_thread(occasions.load))
        aliases = await asyncio.to_thread(_house_aliases, dict(_NAMES))
        located = await devloop_api_area._screen_catalog()
        catalog = [devloop.screens.own_target(devloop_api_area._own_panel_url())] + located["targets"]

        async def one(target: dict, screen: dict) -> tuple[bytes, str]:
            tmp = Path(tempfile.mkdtemp(prefix="brain-after-"))
            try:
                result = await asyncio.wait_for(devloop.screens.capture(
                    tmp, confidential=confidential, aliases=aliases,
                    views=[devloop.after.VIEW], targets=[{**target, "screens": [screen]}],
                    own=False), devloop_api_area.SCREENSHOT_TIMEOUT_S)
                shots = result.get("shots") or []
                if not shots:
                    raise RuntimeError("; ".join(devloop_api_area._error_text(e) for e in
                                                 result.get("errors") or [])[:200]
                                       or "the screen could not be photographed")
                return (tmp / shots[0]["name"]).read_bytes(), shots[0]["name"]
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

        return await devloop.after.run_pass(
            token=token, repo=repo, items=filed, version=version,
            products=data.get("products"), catalog=catalog, capture=one)
    except Exception as exc:  # noqa: BLE001 — a picture, not the loop
        log.warning("devloop: could not photograph a fixed screen: %s", exc)
        return 0


async def _devloop_verify_settle(now: float | None = None) -> dict:
    """Withdraw every open line on *Updates to check* an update made moot
    (`verify.moot`: reopened, fixed again, replaced by a later report about
    the same thing, nothing to try, or unanswered too long), with nothing
    posted; what still stands stays for the person, in the words its report
    is asked in now (`verify.asked_words`). An item left with no line is
    withdrawn, and one whose every line the owner answered is closed.
    Never raises: it is housekeeping in front of the ask."""
    now = time.time() if now is None else now
    done = {"withdrawn": 0, "lines": 0}
    try:
        filed = await asyncio.to_thread(devloop.upstream.all_reports)
        rows = [f for f in await asyncio.to_thread(findings_store.list_all)
                if f.get("source") == devloop.verify.SOURCE
                and f.get("status") in findings_store.LIVE_STATUSES]
        for row in rows:
            def settle(row=row) -> tuple[int, bool]:
                st = devloop.verify.load()
                gone = reworded = 0
                for fp in devloop.verify.fps_for_finding(st, row):
                    if (st.get(fp) or {}).get("answer"):
                        continue
                    if devloop.verify.moot(filed.get(fp), st.get(fp), now, filed):
                        devloop.verify.record_moot(st, fp, now)
                        gone += 1
                    elif devloop.verify.reword(
                            st, fp, devloop.verify.asked_words(filed[fp])):
                        reworded += 1
                if gone or reworded:
                    devloop.verify.save(st)
                left = devloop.verify.lines(st, row["ts"], filed)
                if not devloop.verify.is_row(row) and any(
                        not ln["answer"] for ln in left):
                    return gone, False   # the ask moves these onto the item
                if left and not _verify_row_done(left):
                    return gone, False
                findings_store.settle_and_clear(
                    row["ts"], "not_applicable",
                    note="Withdrawn: nothing left on it to try",
                    said_by=note_author.BRAIN)
                return gone, True
            gone, closed = await asyncio.to_thread(settle)
            done["lines"] += gone
            done["withdrawn"] += int(closed)
        if done["withdrawn"] or done["lines"]:
            log.info("devloop: withdrew %d fix line(s) and %d item(s) an "
                     "update made moot", done["lines"], done["withdrawn"])
    except Exception as exc:  # noqa: BLE001 — housekeeping, not the loop
        log.warning("devloop: could not settle the fix questions: %s", exc)
    return done


def _verify_row_done(lines: list[dict]) -> bool:
    """Whether *Updates to check* closes by itself: every line answered,
    and every answer the owner's own. A line brAIn answered after checking
    for them stays on the card, saying what it found with its Undo, until
    the owner closes the card (#1948)."""
    return bool(lines) and all(ln["answer"] and ln["by"] != "brain"
                               for ln in lines)


def _verify_answer_lines(finding: dict, answers: list[tuple[str, bool, str]],
                         by: str = "owner") -> dict:
    """Answer lines on *Updates to check*: each goes back on its own report
    as the comment the cloud reads (`upstream.owner_answer`: *The owner
    confirms this is fixed*, or *Not fixed on brAIn V: <words>*), and is
    recorded on the line. The item closes once `_verify_row_done`.
    Returns the lines answered, whether the item closed, and an undo
    token that takes back exactly these answers."""
    state = devloop.verify.load()
    mine = set(devloop.verify.fps_for_finding(state, finding))
    done: list[str] = []
    now = time.time()
    for fp, accepted, note in answers:
        rec = state.get(fp) or {}
        if fp not in mine or rec.get("answer"):
            continue
        devloop.upstream.owner_answer(fp, accepted, _verify_said(note, by))
        devloop.verify.record_answer(state, fp, accepted, now, by=by, note=note)
        done.append(fp)
    if done:
        devloop.verify.save(state)
    items = devloop.upstream.all_reports()
    closed = False
    if done and _verify_row_done(devloop.verify.lines(state, finding["ts"], items)):
        findings_store.settle_and_clear(finding["ts"], "not_applicable",
                                        note="Every change answered",
                                        said_by=note_author.BRAIN)
        closed = True
    token = undo_store.record("verify_lines", finding=finding, fps=done,
                              closed=closed) if done else ""
    return {"lines": done, "closed": closed, "undo": token}


def _verify_said(note: str, by: str) -> str:
    """What goes back on a report with its answer: the owner's words, or
    brAIn's own said to be brAIn's."""
    said = " ".join(str(note or "").split())
    if by != note_author.BRAIN:
        return said
    return ("brAIn checked this when the owner asked it to"
            + (f": {said}" if said else "."))


def _verify_undo_lines(entry: dict) -> tuple[bool, dict]:
    """Undo of answered lines: each answer forgotten (a comment already
    posted stands, and the next answer is posted beside it), and the item
    put back when answering them had closed it."""
    finding = entry.get("finding") or {}
    state = devloop.verify.load()
    for fp in entry.get("fps") or []:
        devloop.upstream.forget_owner_answer(fp)
        devloop.verify.forget_answer(state, fp)
    devloop.verify.save(state)
    restored = True
    if entry.get("closed") and findings_store.get(int(finding.get("ts") or 0)) is None:
        restored = findings_store.restore(finding) is not None
        findings_store.unsettle(findings_store.normalize(str(finding.get("text") or "")))
    return restored, findings_area._findings_payload()


async def h_finding_check_line(request: web.Request) -> web.Response:
    """One line's Yes or No on *Updates to check* (#1944)."""
    finding = checks_area._finding_or_404(request)
    if finding.get("source") != devloop.verify.SOURCE:
        raise web.HTTPBadRequest(text="that card has no lines to answer")
    body = await _json_body(request)
    fp = str(body.get("line") or "")
    fixed = body.get("fixed")
    if not isinstance(fixed, bool) or not fp:
        raise web.HTTPBadRequest(text="say which line, and yes or no")
    note = str(body.get("note") or "").strip()[:findings_store.MAX_NOTE]
    out = await asyncio.to_thread(_verify_answer_lines, finding,
                                  [(fp, fixed, note)])
    if not out["lines"]:
        raise web.HTTPConflict(text="That one has already been answered.")
    payload = {**await asyncio.to_thread(case_feed_area._cases_payload),
               "undo": out["undo"],
               "said": "Thanks — noted that it works now" if fixed
               else "Thanks — that goes back to be fixed again"}
    return web.json_response(payload)


async def h_finding_check_undo(request: web.Request) -> web.Response:
    """A line's Undo on *Updates to check*: its answer forgotten, whoever
    gave it — the owner's press or brAIn's own check (#1948) — and the
    line open again. A comment already posted stands, and the next answer
    is posted beside it."""
    finding = checks_area._finding_or_404(request)
    if finding.get("source") != devloop.verify.SOURCE:
        raise web.HTTPBadRequest(text="that card has no lines to answer")
    body = await _json_body(request)
    fp = str(body.get("line") or "")

    def undo() -> bool:
        state = devloop.verify.load()
        if (fp not in devloop.verify.fps_for_finding(state, finding)
                or (state.get(fp) or {}).get("answer") in ("", "moot", None)):
            return False
        devloop.upstream.forget_owner_answer(fp)
        devloop.verify.forget_answer(state, fp)
        devloop.verify.save(state)
        return True

    if not await asyncio.to_thread(undo):
        raise web.HTTPConflict(text="That one has no answer to take back.")
    return web.json_response({**await asyncio.to_thread(case_feed_area._cases_payload),
                              "said": "Taken back — that change is open again"})


async def _end_devloop_verify(finding: dict, spec: dict,
                              note: str) -> tuple[dict, str]:
    """A press on the whole item. Yes answers every line still open as
    fixed and No as not fixed, each on its own report; Dismiss
    withdraws the open lines with nothing posted; and once every line has
    an answer, the press just closes the card. Neither writes a memory
    line: it is a fact about brAIn, not the house."""
    state = await asyncio.to_thread(devloop.verify.load)
    # Every line the item covers that is still waiting for an answer.
    fps = [fp for fp in devloop.verify.fps_for_finding(state, finding)
           if not (state.get(fp) or {}).get("answer")]
    accept = spec.get("label") == "accepted"
    withdraw = spec.get("kind") == "not_applicable"
    by = status_area._note_by()

    def settle() -> dict:
        now = time.time()
        for fp in fps:
            if withdraw:
                devloop.verify.record_moot(state, fp, now)
                continue
            devloop.upstream.owner_answer(fp, accept, _verify_said(note, by))
            devloop.verify.record_answer(state, fp, accept, now, by=by, note=note)
        if fps:
            devloop.verify.save(state)
        # Settled under the kind no scorecard counts: the answer is about
        # a fix to brAIn, and must not read as this producer being right
        # or wrong about the house.
        findings_store.settle_and_clear(finding["ts"], "not_applicable", note=note,
                                        said_by=by)
        return findings_area._findings_payload()

    return await asyncio.to_thread(settle), ""


def _devloop_verify_undo(entry: dict) -> None:
    finding = (entry or {}).get("finding") or {}
    if finding.get("source") != devloop.verify.SOURCE:
        return
    try:
        state = devloop.verify.load()
        # Only what the ending did, a Dismiss's withdrawn lines included: a
        # line answered or withdrawn before it stays as it was.
        fps = [fp for fp in devloop.verify.fps_for_finding(state, finding)
               if (state.get(fp) or {}).get("answer")
               and float((state.get(fp) or {}).get("answered_at") or 0)
               >= float(entry.get("at") or 0) - 5]
        for fp in fps:
            if state[fp]["answer"] != "moot":   # a Dismiss answered nothing
                devloop.upstream.forget_owner_answer(fp)
            devloop.verify.forget_answer(state, fp)
        if fps:
            devloop.verify.save(state)
    except Exception as exc:  # noqa: BLE001
        log.debug("could not undo a fix question: %s", exc)


DEVLOOP_LOOKS: dict = {"running": "", "last": None}


async def _devloop_stream(stream: str, payload: dict, *, topic: str = "",
                          pressed: bool = False) -> dict:
    """One stream's pass. Never raises: a stream that failed says so in
    the status line and leaves the others to run."""
    dl_streams = devloop.streams
    up = devloop.upstream
    # The name is taken from the catalog's own key, never the caller's
    # string: the Run route reads it off a request body.
    stream = next((name for name in devloop.STREAMS if name == stream), "")
    if not stream:
        return {"error": "unknown stream"}
    try:
        version = up._version(payload)
        names = dict(_NAMES)
        if stream == "faults":
            # The add-on log's trouble lines ride on a fault issue, so the
            # cloud fixer reads the traceback rather than guessing at it.
            # Fetched here (a Supervisor call, hourly) and handed in, so
            # the stream stays pure.
            if not await asyncio.to_thread(devloop.stream_on, "faults"):
                rows = []
            else:
                log_text = await asyncio.to_thread(reports.fetch_addon_log)
                rows = dl_streams.faults(payload, log_text)
                # A stream that could not look (Screens with no browser, a
                # capture that failed) is a fault of the loop itself, and
                # this is the stream that files faults and clears them.
                rows += await asyncio.to_thread(up.blind_rows, None, rows)
            return await asyncio.to_thread(up.ingest, "faults", rows, payload, names)
        if stream in ("scorecard", "wrongs"):
            score = await asyncio.to_thread(findings_store.scorecard)
            rows = (dl_streams.scorecard(score, payload, version,
                                         await asyncio.to_thread(up.awaiting_update))
                    if stream == "scorecard" else
                    dl_streams.wrongs(score, await asyncio.to_thread(
                        findings_store._load_settled)))
            return await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "outcomes":
            # The Resident's judgement, graded by the household's answers:
            # the same deterministic join the nightly reflect reads, and
            # the same candidates. Free, and never a model.
            def grade() -> list[dict]:
                graded = outcomes.load_graded(time.time())
                return dl_streams.outcomes(
                    outcomes.report(graded),
                    outcomes.candidates(outcomes.tallies(outcomes.items(graded)),
                                        outcomes_area._refused_at()),
                    version)
            rows = await asyncio.to_thread(grade)
            return await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "unmet":
            rows = await asyncio.to_thread(
                dl_streams.unmet, Path(chat_session.TRANSCRIPT_DIR))
            return await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "snapshot":
            rows = dl_streams.snapshot(names, payload, version)
            return await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "screens":
            # Whatever happens to the pass, it is recorded: a pass that
            # could not look says so (`blind`, a reason class), one that
            # photographed brAIn's own panel says on which release.
            try:
                out = await _devloop_screens(payload, names, version)
            except Exception as exc:  # noqa: BLE001 — recorded, then said
                log.warning("devloop: the screens stream failed: %s", exc)
                await asyncio.to_thread(up.mark_run, "screens")
                out = {"error": f"the screens could not be captured: {textclip.said(exc)}"[:200],
                       "blind": "capture"}
            if out.get("blind"):
                await asyncio.to_thread(
                    up.note_blind, "screens", out["blind"],
                    str(out.get("error") or out.get("skipped") or ""))
            elif not out.get("error"):
                await asyncio.to_thread(up.note_photographed, version)
            await asyncio.to_thread(up.end_pass, "screens")
            return out
        if stream == "liked":
            return await asyncio.to_thread(
                up.ingest, stream,
                await asyncio.to_thread(_devloop_liked, version), payload, names)
        if stream == "morph":
            return await _devloop_morph(payload, names)
        if stream == "siblings":
            return await _devloop_siblings(payload, names)
        if stream == "canary":
            # The house's health on each new release (`devloop/canary.py`).
            settled = await asyncio.to_thread(findings_store._load_settled)
            rows = await asyncio.to_thread(devloop.canary.pass_rows, version, settled)
            return await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "corpus":
            # First looks the household disagreed with, while capture is on.
            on = bool((await asyncio.to_thread(settings_store.load)).get("capture"))
            rows = devloop.corpus.rows(
                await asyncio.to_thread(capture.first_looks) if on else [], on)
            return await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "walkthrough":
            # One run per app that is owed a look, each from the day's cap.
            return await _devloop_walks(payload, names, pressed=pressed)
        # The Claude-run streams. A scheduled one answers to the three gates
        # every unattended run answers to; a press needs only a credential.
        # Both spend from the day's cap, which refuses rather than queues.
        why = ""
        if not engine.get_auth():
            why = "there is no Claude credential"
        elif not pressed:
            held = resident_look_area._resident_gate(await asyncio.to_thread(settings_store.load))
            if held:
                return {"skipped": held}
        if not why and not await asyncio.to_thread(up.spend_run):
            why = "today's run cap is spent"
        if why:
            if stream != "look" or not topic:
                return {"skipped": why}
            # The owner pressed Send on their own words, and there is no
            # run to write them up: they go as they are, and the box under
            # them says why. Skipping here dropped the request with a 202
            # and an empty status line.
            rows = dl_streams.verbatim_rows(topic)
            out = await asyncio.to_thread(up.ingest, stream, rows, payload, names)
            return {**out, "fps": [up.fingerprint(r["where"], r["what"]) for r in rows],
                    "note": f"{why}, so it was filed as you typed it"}
        score = await asyncio.to_thread(findings_store.scorecard)
        unmet = await asyncio.to_thread(
            dl_streams.unmet, Path(chat_session.TRANSCRIPT_DIR))
        context = dl_streams.context_block(
            payload, score, unmet,
            await asyncio.to_thread(findings_store._load_settled))
        if stream == "design":
            # What brAIn showed this house, in its own words: the run is
            # handed it as its subject, the way a look is handed the owner's.
            # Only the rows on the list: a row brAIn set aside, or one
            # somebody settled, sat in it with its hold's reason and read as
            # a card listed beside brAIn's verdict that it should not be
            # (#1409).
            topic = await asyncio.to_thread(
                lambda: dl_streams.design_context(
                    insights_area._insights_listing(),
                    [f for f in (findings_store.listing() or {}).get(
                        "findings") or []
                     if f.get("status") in findings_store.LIVE_STATUSES]))
        result = await _claude(
            engine.run_analyst,
            dl_streams.analyst_prompt(
                stream, context, topic,
                dl_streams.reported_block(await asyncio.to_thread(up.reported)),
                dl_streams.rejected_block(await asyncio.to_thread(up.rejected))),
            dl_streams.analyst_system(stream), eff_model(),
            TIMEOUT_S, ANALYST_MAX_TURNS, "maintenance", job="devloop",
            schema=dl_streams.reply_schema(stream),
            priority=run_queue.PRESS if pressed else run_queue.SCHEDULED)
        _record_usage(result, "devloop")
        rows, unreadable = dl_streams.reply_rows(result, stream, topic) \
            if result and result.get("ok") else ([], "")
        if unreadable:
            # Not "nothing found": a run that answered and could not be
            # read is counted in the loop's status (`/api/devloop`).
            log.warning("devloop: the %s run's reply could not be read (%s): %.200s",
                        stream, unreadable, (result or {}).get("text") or "")
            await asyncio.to_thread(up.note_unreadable, stream, unreadable)
        # The owner pressed Send on their own words: a run that failed or
        # came back empty must not be the reason nothing was filed. Their
        # sentence goes as it is, and the developer reads it.
        if stream == "look" and not rows:
            rows = dl_streams.verbatim_rows(topic)
        if not rows:
            await asyncio.to_thread(up.mark_run, stream)
            if not result or not result.get("ok"):
                return {"error": (result or {}).get("error") or "the run failed"}
            return {"rows": 0}
        out = await asyncio.to_thread(up.ingest, stream, rows, payload, names)
        if stream == "look":
            # Which reports this request became, so the box under it can say
            # where they went rather than only that it was sent.
            out = {**out, "fps": [up.fingerprint(r["where"], r["what"])
                                  for r in rows]}
        return out
    except Exception as exc:  # noqa: BLE001 — one stream, not the loop
        log.warning("devloop: the %s stream failed: %s", stream, exc)
        return {"error": textclip.said(exc)[:200]}


# How long the list of apps the Walkthrough may look at is reused. ⚙ ›
# Developer asks for it on every paint, and the answer is a Supervisor
# call per BRUH add-on.
WALK_APPS_TTL_S = 120
_WALK_APPS: dict = {"at": 0.0, "rows": []}


def _devloop_walk_apps(fresh: bool = False) -> list[dict]:
    """Every app the Walkthrough may look at (`devloop.WALK_APPS`), as this
    house has it: ``[{"key", "name", "installed", "version", "why",
    "screens": [(slug, label)]}]``. brAIn is always here; Morph while its
    switch is on; another BRUH add-on when the Supervisor lists it. The
    screens are the ones the Screens stream photographs (its panel's tabs,
    its Lovelace cards), so a look is sent through names `screenshot_panel`
    takes. Blocking (the Supervisor); never raises."""
    now = time.time()
    if not fresh and _WALK_APPS["rows"] and now - _WALK_APPS["at"] < WALK_APPS_TTL_S:
        return _WALK_APPS["rows"]
    st = devloop.screen_targets
    try:
        located = st.locate(devloop.siblings._get)
        targets = located["targets"] + st.harness_targets(
            devloop_api_area._own_panel_url(), located["versions"])
    except Exception as exc:  # noqa: BLE001 — brAIn's own row still stands
        log.info("devloop: could not list the BRUH apps: %s", exc)
        located, targets = {"versions": {}, "unreached": {}}, []
    own = os.environ.get("ADDON_VERSION", "dev")[:40]
    rows = []
    for key, spec in devloop.WALK_APPS.items():
        name = spec["name"]
        if key == "brain":
            row = {"installed": True, "version": own, "why": "",
                   "screens": [(slug, label) for slug, label, _s in
                               devloop.own_screens.every()]}
        elif key == "morph":
            on = st.morph_on()
            row = {"installed": on, "version": own if on else "",
                   "why": "" if on else "the Morph dashboard is switched off in Features",
                   "screens": []}
        else:
            installed = name in located["versions"]
            why = str(located["unreached"].get(name) or "")
            row = {"installed": installed,
                   "version": str(located["versions"].get(name) or ""),
                   "why": why if installed else "not installed",
                   "screens": [(scr["slug"], scr["label"]) for t in targets
                               if t.get("key") == key for scr in t["screens"]]}
        rows.append({"key": key, "name": name, **row})
    _WALK_APPS.update(at=now, rows=rows)
    return rows


def _devloop_walk_rows() -> list[dict]:
    """The apps as ⚙ › Developer lists them: each with its switch, when it
    was last looked at, on which version, and what came of it."""
    switched = devloop.load_settings().get("walks") or {}
    state = devloop.upstream.walk_state()
    out = []
    for app in _devloop_walk_apps():
        last = state.get(app["key"]) or {}
        out.append({"key": app["key"], "name": app["name"],
                    "installed": app["installed"], "version": app["version"],
                    "why": app["why"], "screens": len(app["screens"]),
                    "on": bool(switched.get(app["key"])),
                    "looked_at": float(last.get("at") or 0),
                    "looked_version": str(last.get("version") or ""),
                    "rows": int(last.get("rows") or 0),
                    "error": str(last.get("error") or "")})
    return out


def _devloop_walk_topic(app: dict) -> str:
    """What one look is sent through: Morph's card and section ids off the
    dashboard the house runs (a missing file is said, not guessed), any
    other app's screens by the names the screenshot tool takes."""
    if app["key"] != "morph":
        return devloop.streams.screen_targets(app["name"], app["screens"])
    try:
        text = (Path(os.environ.get("BRAIN_MORPH_DASHBOARD",
                                    "/config/morph/dashboard.yaml"))
                .read_text(encoding="utf-8", errors="replace"))
    except OSError:
        text = ""
    return devloop.streams.morph_targets(text)


async def _devloop_walks(payload: dict, names: dict, *, pressed: bool = False,
                         only: str = "") -> dict:
    """The Walkthrough: one read-only Claude run per app, each counted
    against the day's run cap.

    A scheduled pass looks at the apps switched on in ⚙ › Developer whose
    version has not been looked at, oldest-looked first, and stops when
    the cap is spent: the apps left over lead the next pass
    (`upstream.walks_due`). The stream's Run looks at every switched-on
    app whatever its version. ``only`` is one app's "Look at …": that app,
    switch on or off, and still from the cap. Every row is filed for the
    app the run was shown, through the review hold, the caps and the
    redaction every stream's rows go through."""
    dl_streams, up = devloop.streams, devloop.upstream
    if await asyncio.to_thread(up.runs_left) <= 0:
        # Asked first: a pass still owed is retried every tick until the
        # cap has room, and this costs it nothing.
        return {"skipped": "today's Claude run limit is spent"}
    apps = await asyncio.to_thread(_devloop_walk_apps, pressed or bool(only))
    by_key = {a["key"]: a for a in apps}
    if only:
        app = by_key.get(only)
        if app is None:
            return {"error": f"unknown app: {only}"}
        if not app["installed"]:
            return {"skipped": f"{app['name']} cannot be looked at: {app['why']}"}
        due = [only]
    else:
        settings = await asyncio.to_thread(devloop.load_settings)
        due = await asyncio.to_thread(
            up.walks_due, apps, settings.get("walks") or {}, None, pressed)
    if not due:
        await asyncio.to_thread(up.mark_run, "walkthrough")
        return {"skipped": "every app switched on for looking was already "
                           "looked at on the version it runs"}
    if not engine.get_auth():
        return {"skipped": "there is no Claude credential"}
    if not pressed:
        held = resident_look_area._resident_gate(await asyncio.to_thread(settings_store.load))
        if held:
            return {"skipped": held}
    score = await asyncio.to_thread(findings_store.scorecard)
    unmet = await asyncio.to_thread(
        dl_streams.unmet, Path(chat_session.TRANSCRIPT_DIR))
    context = dl_streams.context_block(
        payload, score, unmet,
        await asyncio.to_thread(findings_store._load_settled))
    products = {a["name"]: a["version"] for a in apps
                if a["installed"] and a["name"] in devloop.siblings.PRODUCTS}
    looked, waiting, total, added, failed = [], [], 0, 0, ""
    for position, key in enumerate(due):
        app = by_key[key]
        if not await asyncio.to_thread(up.spend_run):
            # The cap refuses rather than queues: what is left waits, and
            # is first next time because it was looked at longest ago.
            waiting = [by_key[k]["name"] for k in due[position:]]
            break
        topic = await asyncio.to_thread(_devloop_walk_topic, app)
        result = await _claude(
            engine.run_analyst,
            dl_streams.analyst_prompt(
                "walkthrough", context, topic,
                dl_streams.reported_block(await asyncio.to_thread(up.reported)),
                dl_streams.rejected_block(await asyncio.to_thread(up.rejected)),
                app=("brAIn's own screens" if key == "brain"
                     else "Morph, brAIn's dashboard" if key == "morph"
                     else app["name"])),
            dl_streams.walk_system(key, app["name"], bool(app["screens"]) or key == "morph"),
            eff_model(), TIMEOUT_S, ANALYST_MAX_TURNS, "maintenance", job="devloop",
            schema=dl_streams.reply_schema("walkthrough"),
            priority=run_queue.PRESS if pressed else run_queue.SCHEDULED)
        _record_usage(result, "devloop")
        ok = bool(result and result.get("ok"))
        rows, unreadable = dl_streams.reply_rows(
            result, "walkthrough", topic, app["name"]) if ok else ([], "")
        if unreadable:
            log.warning("devloop: the look at %s could not be read (%s): %.200s",
                        app["name"], unreadable, (result or {}).get("text") or "")
            await asyncio.to_thread(up.note_unreadable, "walkthrough", unreadable)
        error = ("" if ok and not unreadable else unreadable
                 or str((result or {}).get("error") or "the run failed"))
        if rows:
            out = await asyncio.to_thread(up.ingest, "walkthrough", rows, payload,
                                          names, products=products)
            added += int(out.get("added") or 0)
            total += len(rows)
        await asyncio.to_thread(up.note_walk, key, app["version"], len(rows), error)
        looked.append(app["name"])
        failed = failed or (f"{app['name']}: {error}" if error else "")
        _beat("devloop")
    if not looked:
        return {"skipped": "today's Claude run limit is spent", "waiting": waiting}
    out = {"stream": "walkthrough", "rows": total, "added": added,
           "looked": looked, "waiting": waiting}
    if waiting:
        # Not stamped as run: the pass is still owed, and is taken up when
        # the cap has room again, with these first.
        out["note"] = ("today's Claude run limit is spent, so "
                       + ", ".join(waiting) + " will be looked at next")
    elif not only:
        await asyncio.to_thread(up.mark_run, "walkthrough")
    if failed and not total:
        out["error"] = failed[:200]
    return out


def _devloop_liked(version: str) -> list[dict]:
    """The Liked stream's rows: what the household agreed with, thanked and
    kept, read from stores brAIn already has and counted by
    `streams.liked`. Each store is its own try: one that cannot be read
    leaves its section out and the others standing. Blocking."""
    signals: dict = {}
    readers = {
        "settled": findings_store._load_settled,
        "presence": presence.load,
        "proposals": proposals.listing,
        "fixes": lambda: interventions.read().get("rows") or [],
        # Morph's suggestions file, in brAIn's own container since 4.0.
        "morph": lambda: json.loads(Path(os.environ.get(
            "MORPH_DATA", "/data/morph"), "suggestions.json").read_text(encoding="utf-8")),
        "discussions": lambda: devloop.streams.discussions(
            Path(chat_session.TRANSCRIPT_DIR)),
    }
    for name, read in readers.items():
        try:
            signals[name] = read()
        except Exception as exc:  # noqa: BLE001 — one section, not the stream
            log.debug("devloop liked: could not read %s: %s", name, exc)
    return devloop.streams.liked(signals, version)


MORPH_SHARED = Path(os.environ.get("BRAIN_MORPH_SHARED", "/config/.morph"))


async def _devloop_morph(payload: dict, names: dict) -> dict:
    """File what Morph published about its own code, and tell Morph it was
    picked up — its Settings view says when, so "nothing filed" can be told
    apart from "nobody came". Morph absent is a skip, never an empty pass: an
    empty pass would tell every open Morph issue it had not been seen since.
    """
    outbox = MORPH_SHARED / "devloop" / "outbox.json"
    rows = await asyncio.to_thread(devloop.streams.morph, outbox)
    if rows is None:
        return {"skipped": "The Morph dashboard is off, or has published nothing yet"}
    out = await asyncio.to_thread(devloop.upstream.ingest, "morph", rows, payload, names)

    def _ack() -> None:
        try:
            atomic_write.write_text(MORPH_SHARED / "devloop" / "ack.json", json.dumps(
                {"at": time.time(), "filed": len(rows), "loop_on": True}))
        except OSError as exc:
            log.info("devloop: could not tell Morph its reports were read: %s", exc)

    await asyncio.to_thread(_ack)
    return out


async def _bruh_addons(setup: bool = False) -> dict:
    """Every installed BRUH add-on as `devloop.siblings` sees it: the
    Supervisor's state and log for each, and Home Assistant's own error
    log, which is a WebSocket read and so is fetched here. With ``setup``,
    also Core's config entries and the flows waiting for a person
    (`siblings.integration_setup`), on the same socket."""
    entries = config_entries = flows = None
    commands = [{"type": "system_log/list"}]
    if setup:
        commands += [{"type": "config_entries/get"}, {"type": "config_entries/flow/progress"}]
    try:
        import aiohttp  # noqa: PLC0415 — the client half, deferred like ha_data
        import ha_data  # noqa: PLC0415
        async with aiohttp.ClientSession() as session:
            answer = await ha_data._ws_commands(session, commands)
        answer = list(answer or []) + [None] * len(commands)
        entries = answer[0] if isinstance(answer[0], list) else None
        config_entries = answer[1] if setup and isinstance(answer[1], list) else None
        flows = answer[2] if setup and isinstance(answer[2], list) else None
    except Exception as exc:  # noqa: BLE001 — the log is one source of four
        log.info("devloop: could not read Home Assistant's log: %s", exc)
    collected = await asyncio.to_thread(devloop.siblings.collect, entries)
    if setup:
        collected.update(config_entries=config_entries, flows=flows)
    return collected


async def _devloop_siblings(payload: dict, names: dict) -> dict:
    """The other BRUH add-ons' faults, read from outside (`devloop/siblings.py`).
    A Supervisor that could not be asked is a skip, never an empty pass:
    an empty pass would tell every open report it had not been seen since."""
    collected = await _bruh_addons()
    if collected.get("error"):
        return {"skipped": collected["error"]}
    marks = await asyncio.to_thread(devloop.siblings.load_marks)
    rows = devloop.siblings.rows(collected, marks)
    out = await asyncio.to_thread(
        devloop.upstream.ingest, "siblings", rows, payload, names,
        products=devloop.siblings.products(collected),
        unread=tuple(collected.get("unread") or ()))
    if not out.get("error"):
        await asyncio.to_thread(devloop.siblings.save_marks, collected, marks)
    return out


# The Screens pass's own time is `screens.pass_budget` (what it has to
# photograph); this is only the margin past it before a browser that has
# stopped answering altogether is given up on.
DEVLOOP_SCREENS_GRACE_S = 120


async def _devloop_screens(payload: dict, names: dict, version: str) -> dict:
    """Photograph the panel, redacted, and file the release's one issue.

    The confidential strings are read off the house first, and a house that
    could not be read is not photographed: a calendar event that could not
    be looked up is one that could not be blanked."""
    screens = devloop.screens
    # Stamped as run before anything is looked at, and again when it ends: a
    # pass that brAIn is stopped in the middle of never gets to its end, and
    # stamped only there it began again at every start. A box with no browser
    # is asked again on the stream's schedule for the same reason.
    await asyncio.to_thread(devloop.upstream.begin_pass, "screens")
    if not screens.find_browser():
        return {"skipped": "Chromium is not installed on this box",
                "blind": "browser"}
    blind = "states"
    try:
        import aiohttp

        import ha_data  # deferred so the module loads without aiohttp in tests
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states", timeout=60)
    except Exception as exc:  # noqa: BLE001
        states = None
        log.info("devloop screens: could not read the states: %s", exc)
        # Home Assistant not answering is the outage the checks pass
        # reports once; the reason class lets Faults say it there.
        if reports.ha_did_not_answer(exc):
            blind = devloop.upstream.HA_DOWN_REASON
    if not isinstance(states, list):
        await asyncio.to_thread(devloop.upstream.mark_run, "screens")
        return {"error": ("could not read the house's calendars and addresses "
                          "to blank them, so nothing was photographed"),
                "blind": blind}
    confidential = screens.confidential_strings(
        states, await asyncio.to_thread(occasions.load))
    aliases = await asyncio.to_thread(_house_aliases, names)
    base = devloop.data_dir()
    out_dir = screens.new_capture_dir(base)
    located = await devloop_api_area._screen_catalog()
    # The screens a previous pass ran out of time for go first after
    # brAIn's own, and the pass's time is what it has to photograph (#890).
    targets = screens.order_targets(
        located["targets"], await asyncio.to_thread(devloop.upstream.screens_left))
    # Its own tabs, and the sections of ⚙ whose turn it is.
    own = devloop.own_screens.for_pass(
        await asyncio.to_thread(devloop.upstream.sections_taken))
    budget = screens.pass_budget(targets, screens=own)
    progress: dict = {"planned": screens.planned(targets, screens=own),
                      "done": 0, "captured": 0}
    try:
        # The capture stops itself at the deadline with what it has; the
        # outer limit is only for a browser that stopped answering at all.
        result = await asyncio.wait_for(
            screens.capture(out_dir, confidential=confidential, aliases=aliases,
                            url=devloop_api_area._own_panel_url(), screens=own, targets=targets,
                            deadline=time.monotonic() + budget, progress=progress),
            budget + DEVLOOP_SCREENS_GRACE_S)
    except Exception as exc:  # noqa: BLE001 — a capture that failed sends nothing
        shutil.rmtree(out_dir, ignore_errors=True)
        await asyncio.to_thread(devloop.upstream.mark_run, "screens")
        why = (f"timed out after {budget + DEVLOOP_SCREENS_GRACE_S:.0f} s, "
               f"{progress.get('captured', 0)} of {progress.get('planned', 0)} screens captured"
               if isinstance(exc, asyncio.TimeoutError) else textclip.said(exc))
        return {"error": f"the screens could not be captured: {why}"[:200],
                "blind": "capture"}
    await asyncio.to_thread(screens.prune, base, out_dir.name,
                            await asyncio.to_thread(devloop.upstream.waiting_captures))
    await asyncio.to_thread(devloop.upstream.note_screens_left, result.get("left") or [])
    await asyncio.to_thread(devloop.upstream.note_sections_taken, result.get("opened") or [])
    rows = screens.rows(result, version, out_dir.name,
                        versions=located["versions"], unreached=located["unreached"])
    taken = len(result.get("shots") or [])
    late = (f"timed out after {budget:.0f} s, {taken} of "
            f"{result.get('planned') or progress.get('planned', 0)} screens captured"
            if result.get("timed_out") else "")
    if not rows:
        await asyncio.to_thread(devloop.upstream.mark_run, "screens")
        if late:
            return {"error": f"the screens could not be captured: {late}"[:200],
                    "blind": "capture"}
        return {"error": "no screen could be captured and redacted: "
                         + "; ".join(devloop_api_area._error_text(e) for e in result.get("errors") or [])[:160],
                "blind": "redaction"}
    # What this pass did not finish keeps its reports as they are (not
    # "not seen since"), and is taken first next time.
    out = await asyncio.to_thread(devloop.upstream.ingest, "screens", rows,
                                  payload, names, products=located["versions"],
                                  unread=[p for p in result.get("unfinished") or []
                                          if p != "brAIn"])
    out = {**out, "shots": taken, "problems": len(result.get("problems") or [])}
    if late:
        out["note"] = late + "; the rest are taken first on the next pass"
    if not any((s.get("product") or "brAIn") == "brAIn"
               for s in result.get("shots") or [] if isinstance(s, dict)):
        # The other add-ons' issues are filed, and this release's own
        # panel is still not photographed: said, and tried again.
        out["blind"] = "own-panel"
    return out


def routes(app: web.Application) -> None:
    app.router.add_post("/api/finding/{ts}/check", h_finding_check_line)
    app.router.add_post("/api/finding/{ts}/check/undo", h_finding_check_undo)
