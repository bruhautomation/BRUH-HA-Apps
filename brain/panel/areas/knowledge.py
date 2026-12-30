"""Memory: the inbox, memory.md, facts, guesses, and the clean-up."""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from aiohttp import web

import atomic_write
import baselines
import card_tags
import engine
import fact_words
import facts_store
import features
import findings_store
import garden_facts
import habit_lookup
import house_book
import hypotheses
import knowledge_store
import manual_ledger
import memory_cleanup
import memory_history
import milestones
import note_author
import override_ledger
import routines
import run_queue
import run_sources
import shadow
import trials
import undo_store

import areas.card_runs as card_runs_area
import areas.chat_context as chat_context_area
import areas.checks as checks_area
import areas.findings as findings_area
import areas.house_facts as house_facts_area
import areas.learning as learning_area
import areas.maintainer as maintainer_area
import areas.resident_look as resident_look_area
import areas.schedule as schedule_area
import areas.status as status_area
import areas.timed as timed_area
import areas.undo as undo_area
from areas.options import (
    CONSOLIDATE_BUSY_RC, CONSOLIDATE_LOCK, CONSOLIDATE_SCRIPT,
    CONSOLIDATE_TIMEOUT_S, INBOX_LIST_MAX, MAX_INBOX_TEXT, MAX_MEMORY_CHARS,
    MEMORY_DIR, MEMORY_INBOX_DIR, MEMORY_MARKER_FILE, MEMORY_STATE,
    SHARED_MEMORY_FILE, _answer, _consolidation_running,
    _consolidation_running_for, _process_start,
)
from areas.common import (
    _FACTS_CTX, _NAMES, _claude, _json_body, _queue_memory_fact, _read_json,
    _read_shared_memory, _submit_memory,
)
from areas.jobs import JOBS, _insight_path

log = logging.getLogger("brain")

# -- card tags --------------------------------------------------------------

async def h_card_tags_put(request: web.Request) -> web.Response:
    """Replace one card's visible tags. Stored as a diff — see card_tags."""
    card_id = request.match_info["id"]
    insight = await asyncio.to_thread(_read_json, _insight_path(card_id))
    if insight is None:
        raise web.HTTPNotFound(text="no such card")
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("tags"), list):
        raise web.HTTPBadRequest(text="tags must be a list of strings")
    tags = await asyncio.to_thread(card_tags.set_tags, card_id, insight, body["tags"])
    return web.json_response({"id": card_id, "tags": tags})


def _write_shared_memory(text: str) -> None:
    atomic_write.write_text(SHARED_MEMORY_FILE, text)


# `FORGET:` lines are still a thing the consolidator understands — `brain
# memory forget` writes them from the terminal — but the panel no longer
# does. Its ✕ acts on the filing queue, where the fact has not reached the
# document yet and there is nothing to strike from it; a line already in
# memory.md is edited out of memory.md, in the editor beside the queue.


# -- the knowledge cards: what brAIn learned about itself learning ----------

async def h_knowledge_cards(request: web.Request) -> web.Response:
    """Every milestone card there is, plus what is still being waited for.

    The two together because they are one screen: a card that exists and
    a measurement that has not landed are the same question asked at two
    different times, and a list of cards with no sense of what is coming
    reads as everything brAIn is ever going to know.
    """
    cards = await asyncio.to_thread(milestones.list_cards)
    settled = await asyncio.to_thread(milestones.settled)
    return web.json_response({
        "cards": cards,
        # A card built without a run (the garden's season) is not a
        # measurement anybody is waiting on, so it is never listed here.
        "pending": [{"id": m["id"], "store": m["store"], "title": m["title"]}
                    for m in milestones.MILESTONES
                    if m["id"] not in settled and not m.get("card")],
        "running": [j for j in (JOBS.get(learning_area._milestone_job_id(m["id"])) or {}
                                for m in milestones.MILESTONES)
                    if j.get("state") in ("queued", "generating")],
    })


async def h_knowledge_card(request: web.Request) -> web.Response:
    card = await asyncio.to_thread(
        milestones.get_card, request.match_info["card_id"])
    if card is None:
        raise web.HTTPNotFound(text="no such knowledge card")
    return web.json_response(card)


async def h_knowledge_card_refresh(request: web.Request) -> web.Response:
    """Make this card again, on demand.

    The only thing that clears a settled milestone. A person asking for
    it again is the one case where re-running is not the loop the settled
    key exists to prevent — and it re-reads the store rather than
    replaying the stored prompt, because what the card should say is
    whatever is true now.
    """
    card_id = request.match_info["card_id"]
    entry = milestones.get(card_id)
    if entry is None:
        raise web.HTTPNotFound(text="no such knowledge card")
    now = time.time()
    if entry.get("card"):
        # Built from the garden's figures now, with no run and so no
        # credential: the states read again, the season taken from them.
        season = garden_facts.season_end(await timed_area._timed_states() or {}, now)
        if not season or not entry["ready"]({}, season):
            return web.json_response(
                {"error": "BRUH Garden does not show a finished season right now"},
                status=409)
        await asyncio.to_thread(
            milestones.save_card, card_id, entry["card"](season),
            entry["mark"]({}, season), "you asked for it again", now)
        return web.json_response({"id": card_id, "queued": False,
                                  "made": True})
    if not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first")
    snapshot = await card_runs_area._house_snapshot(now)
    payloads = await asyncio.to_thread(learning_area._milestone_payloads)
    prog = (snapshot.get("stores") or {}).get(entry["store"]) or {}
    payload = payloads.get(entry["store"]) or {}
    if not entry["ready"](prog, payload):
        # Not an error: the measurement really is not there any more (a
        # store rebuilt from a shorter history, a meter removed), and
        # saying so beats a card written from numbers that have gone.
        return web.json_response(
            {"error": "that measurement does not have an answer right now",
             "state": prog.get("state"), "reason": prog.get("reason")},
            status=409)
    was = await asyncio.to_thread(milestones.last_mark, card_id)
    await asyncio.to_thread(milestones.unsettle, card_id)
    queued = schedule_area._enqueue(
        learning_area._milestone_job_id(card_id), kind="milestone", milestone=card_id,
        prompt=milestones.prompt_for(entry, prog, payload, was),
        mark=entry["mark"](prog, payload), because="you asked for it again",
        title=entry["title"])
    return web.json_response({"id": card_id, "queued": queued})


def _last_consolidated() -> int:
    """When the consolidator last completed a pass (epoch seconds, 0 = never)."""
    try:
        return int(MEMORY_MARKER_FILE.stat().st_mtime)
    except OSError:
        return 0


def _inbox_id(source: str, fact: str) -> str:
    """A stable id for one queued line, derived from what it says.

    The inbox is append-only JSONL written by half a dozen callers, none of
    which stamps an id, and `ts` is not unique — an insight run queues three
    facts inside the same second. Content is what identifies a line here:
    two lines that say the same thing from the same source ARE the same
    fact, and deleting one should take both.
    """
    return hashlib.sha256(
        f"{source}\x00{fact}".encode("utf-8", "replace")).hexdigest()[:16]


def _inbox_lines() -> list[tuple[Path, dict]]:
    """Every queued line with the file it came from, oldest file first."""
    out: list[tuple[Path, dict]] = []
    try:
        paths = sorted(MEMORY_INBOX_DIR.glob("*.jsonl"))
    except OSError:
        return out
    for path in paths:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                # A torn line is not a fact. It must not take the tab down,
                # and it must not be counted as something waiting either.
                continue
            if isinstance(obj, dict) and str(obj.get("fact") or "").strip():
                out.append((path, obj))
    return out


def _inbox_items(limit: int = INBOX_LIST_MAX) -> list[dict]:
    """What is actually waiting for the consolidator, newest last.

    This is THE queue — the same lines the consolidator will read, not a
    reconstruction of them. The Memory tab used to derive its list from the
    facts ledger instead, keeping anything whose `ts` postdated the last
    consolidation, which is a different population entirely: the ledger only
    holds what the ANALYST discovered, while the inbox holds that plus
    corrections, confirmed guesses, facts taught from the panel, voice,
    study sessions and anything another add-on dropped in /share. So the
    count said nine and the list showed four, and neither was wrong — they
    were answers to different questions.
    """
    seen: set[str] = set()
    items: list[dict] = []
    for _path, obj in _inbox_lines():
        fact = str(obj["fact"]).strip()
        source = str(obj.get("source") or "")
        key = _inbox_id(source, fact)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "id": key,
            "ts": int(obj.get("ts") or 0),
            "source": source,
            "text": fact[:MAX_INBOX_TEXT],
            "confidence": str(obj.get("confidence") or ""),
        })
    return items[-limit:]


def _inbox_pending() -> int:
    """How many DISTINCT facts are waiting — the number beside the button.

    Distinct, because that is what the list shows and the two have to agree:
    a fact queued twice (a study session re-filing what an insight run
    already queued) is one thing waiting, not two.
    """
    return len({_inbox_id(str(o.get("source") or ""), str(o["fact"]).strip())
                for _p, o in _inbox_lines()})


def _inbox_fingerprint(path: Path) -> tuple | None:
    """What this inbox file was when we read it, or None if it is not there.

    The inode rides along with the mtime and the size because the thing
    being guarded against is a file that went away and came back: the
    consolidator archives what it consumes by MOVING it into `processed/`,
    and a name that is free again is a name anything may reuse.
    """
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _consolidator_shared_fd() -> int | None:
    """Hold the consolidator's lock shared, or None if we could not.

    `_consolidation_running`'s probe, kept open instead of released: while
    this fd holds LOCK_SH nothing can take the exclusive lock a pass runs
    under, so the inbox cannot be archived out from under a read. Opened
    read-only (`O_RDONLY`, never a truncating write) for the reason
    CLAUDE.md gives — `9<` and not `9>` — and non-blocking, because asking
    a question must never be something a real pass makes us wait on. A
    refusal here is not an error: it means a pass IS running, and the
    fingerprint check below is what covers that case.

    Its own helper rather than a store's lock: this is one named file that
    a shell script owns and takes exclusively for a whole pass, so what is
    wanted is that exact path, shared, with no wait at all — where a store
    locks a sidecar beside itself and can afford to queue behind one.
    """
    try:
        fd = os.open(CONSOLIDATE_LOCK, os.O_RDONLY)
    except OSError:
        return None               # no lock file yet: nothing has ever run
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


@contextlib.contextmanager
def _consolidator_held_shared():
    """`_consolidator_shared_fd` as a `with`: the fd is closed on every
    exit from the block, in the one function that opened it, which is
    the shape a static reader can follow. Yields whether it is held."""
    fd = _consolidator_shared_fd()
    try:
        yield fd is not None
    finally:
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                # Closing drops the lock anyway — this is the tidy half,
                # and a caller can do nothing with the news it failed.
                pass
            os.close(fd)


def _drop_from_inbox(item_id: str) -> bool:
    """Take a fact out of the queue before it reaches the document.

    Nothing is queued for removal afterwards: an inbox line has by
    definition never been filed (the consolidator archives what it consumes),
    so there is nothing in memory.md to forget. That is the difference from
    deleting a fact the document already holds.

    **A rewrite is a write of what we READ, and between the two the file
    may have stopped existing.** The consolidator is a separate process: it
    takes the queue, files it into `memory.md` and MOVES the inbox file into
    `processed/`. Land a rewrite after that and `atomic_write` creates the
    file again at its inbox path — carrying every line but the dropped one,
    all of them already in the document — so a press that removes one fact
    resurrects the other nineteen as pending, and the next pass files them a
    second time. Two guards, in the order they can be afforded. The
    consolidator's lock is taken **shared** around the read and the write,
    which is the whole race closed for as long as a pass is not already
    running; and because a refusal to take it means exactly that a pass IS
    running, each file is fingerprinted at read time and rewritten only if
    it is still the same file. "I could not tell" leaves the line in the
    queue, which is the old behaviour and is not a data loss — the pass that
    moved the file has already filed the fact.
    """
    with _consolidator_held_shared():
        kept: dict[Path, list[dict]] = {}
        dropped: set[Path] = set()
        lines: set[tuple[str, str]] = set()
        for path, obj in _inbox_lines():
            source, fact = str(obj.get("source") or ""), str(obj["fact"]).strip()
            if _inbox_id(source, fact) == item_id:
                dropped.add(path)
                lines.add((source, fact))
            else:
                kept.setdefault(path, []).append(obj)
        if not dropped:
            return False
        # The facts store read this line within a minute of it being
        # queued, so "never filed" stopped being true of an inbox line the
        # day that store existed: the ✕ and every Undo that comes through
        # here took the line out of the queue and left the fact asserting
        # it to every run. Forgotten from the store first, because that
        # half cannot race the consolidator.
        for source, fact in lines:
            _forget_queued_fact(source, fact)
        before = {path: _inbox_fingerprint(path) for path in dropped}
        # Only the files that actually held it are rewritten. Rewriting the
        # rest would drop any torn line they carry, which _inbox_lines skips
        # over — tidying a file we had no reason to touch is not this
        # function's job.
        for path in dropped:
            stamp = before[path]
            if stamp is None or _inbox_fingerprint(path) != stamp:
                # Archived, rewritten or rotated since the read. Whatever it
                # is now, it is not the file these lines came out of.
                log.info("inbox file %s moved while dropping a line — "
                         "leaving it alone", path.name)
                continue
            lines = kept.get(path, [])
            try:
                if lines:
                    atomic_write.write_lines(path, lines)
                else:
                    path.unlink()
            except OSError as exc:
                # Best effort: a line we could not remove is filed at the next
                # pass, which is the old behaviour and not a data loss.
                log.debug("inbox rewrite failed for %s: %s", path, exc)
        # True because the line MATCHED, which is the claim the caller acts
        # on: it is not in the queue any more, whether this rewrote the file
        # or a pass took the whole thing while we were reading it.
        return True


def _forget_queued_fact(source: str, fact: str) -> None:
    """Take the facts store's copy of one queued line out. Never raises."""
    try:
        facts_store.forget_text(fact, source=source)
    except Exception as exc:  # noqa: BLE001 — the queue half is the press
        log.debug("could not forget the filed copy of a queued line: %s", exc)


def _unqueue_fact(source: str, fact: str) -> bool:
    """An undo's memory half: out of the queue AND out of the store.

    The queue half finds nothing when a pass has already filed the line
    (the token outlives a pass now and then), and the store's copy has to
    go either way — a store still asserting the ending an Undo reversed is
    the same press counted as half undone. Returns whether the line was
    still in the queue, which is `_drop_from_inbox`'s own answer.
    """
    if _drop_from_inbox(_inbox_id(source, fact)):
        return True
    _forget_queued_fact(source, fact)
    return False


def _memory_state() -> dict:
    """What the Memory tab needs to know about consolidation right now.

    Two different things get called "merging" and the tab should say which:
    a pass that is *running* (the lock is held, by the daemon or by the
    button) and one that is merely *queued* (you added a fact and the next
    scheduled pass will pick it up). Reporting only the second is what made
    a background pass look like nothing happening.
    """
    running = _consolidation_running()
    state = dict(MEMORY_STATE)
    state["running"] = running
    # The button's own flag stays authoritative for "you asked for this" —
    # the lock cannot tell us who started a pass.
    state["by"] = "you" if state.get("merging") else "schedule"
    state["merging"] = bool(state.get("merging") or running)
    # Only meaningful while a pass is actually in flight; a marker left by a
    # killed one would otherwise read as a pass running since last Tuesday.
    state["running_for"] = _consolidation_running_for() if running else 0
    state["stale_hours"] = _consolidation_stale_hours()
    # A failure we remember is only news until something else succeeds. The
    # daemon's passes never touch MEMORY_STATE — it only knows about ours —
    # so without this the tab would keep showing the reason one pass failed
    # long after the next one had quietly filed everything.
    if state.get("error") and _last_consolidated() > int(state.get("done_at") or 0):
        state["error"] = ""
    return state


# The consolidator runs daily, so a queue that has been waiting appreciably
# longer than that is a consolidator that is not running — not a busy one.
STALE_AFTER_H = 26


def _consolidation_stale_hours() -> float:
    """How long facts have been queued with nothing filing them, or 0.

    This exists because the failure it surfaces hid for weeks. The lock was
    calling `flock -w`, which BusyBox — Alpine's flock, which is what this
    add-on runs on — rejects with the same exit status as "the lock is
    held". So every pass reported contention, did nothing, and said so only
    in the add-on log. The document went stale, the queue grew, and every
    screen a user looks at said everything was fine.

    Nothing here can detect that specific cause, and it should not try to:
    what it detects is the symptom common to every cause, which is facts
    waiting and no pass landing.
    """
    try:
        pending = _inbox_pending()
    except Exception:  # noqa: BLE001 - a status field must never raise
        return 0.0
    if not pending:
        return 0.0
    try:
        last = (MEMORY_DIR / ".last_consolidated").stat().st_mtime
    except OSError:
        # Never consolidated. Only news once there has been time to.
        last = _process_start
    hours = (time.time() - last) / 3600.0
    return round(hours, 1) if hours >= STALE_AFTER_H else 0.0


async def h_knowledge(request: web.Request) -> web.Response:
    """Everything the analyst has learned, in one payload for the panel.

    `hypotheses` is still here and is still the open queue — the Memory tab
    no longer renders it (guesses to confirm are decisions, and decisions
    live on the Findings tab), but the budget is what the prompt builder
    asks for and the list is what `brain memory hypotheses` prints.
    """
    def queue() -> tuple[list[dict], int]:
        # One read for the list and its count, so the two cannot disagree —
        # which is exactly how "9 things waiting" came to sit above 4 cards.
        return _inbox_items(), _inbox_pending()

    inbox, pending = await asyncio.to_thread(queue)
    # Current before it is listed: a fact taught a minute ago is the one
    # somebody opened the tab to see.
    await asyncio.to_thread(resident_look_area._ingest_facts)
    facts = await asyncio.to_thread(_facts_payload)
    return web.json_response({
        "inbox": inbox,
        "facts": facts["facts"],
        "facts_summary": facts["summary"],
        "hypotheses": hypotheses.list_all("open"),
        "hypothesis_budget": hypotheses.budget(),
        "shared_memory": _read_shared_memory(),
        "memory_state": await asyncio.to_thread(_memory_state),
        "inbox_pending": pending,
    })


FACTS_LIST_MAX = 200


def _facts_payload(query: str = "", subject: str = "",
                   limit: int = FACTS_LIST_MAX, used: bool = False) -> dict:
    rows = facts_store.recall(query=query, subject=subject, used=used,
                              limit=max(1, min(int(limit), FACTS_LIST_MAX)))
    known = run_sources.lookup([r.get("run_id") for r in rows
                                if r.get("run_id")])
    for row in rows:
        # Provenance the House view can follow: a run id the ledger knows
        # opens in the reader every other engine-store run opens in. An
        # id nothing claimed is still shown — it is a fact about the
        # fact — and simply has no link.
        row["run_source"] = known.get(row.get("run_id") or "", "")
    return {"facts": rows, "summary": facts_store.summary(),
            "count": len(rows)}


async def h_facts(request: web.Request) -> web.Response:
    """What brAIn holds as facts, ranked for a question or a subject: the
    `recall` tool's half, so what it answers with counts as used."""
    q = request.query
    try:
        limit = int(q.get("limit") or FACTS_LIST_MAX)
    except ValueError:
        limit = FACTS_LIST_MAX
    return web.json_response(await asyncio.to_thread(
        _facts_payload, str(q.get("query") or "")[:200],
        str(q.get("subject") or "")[:255], limit, True))


def _fact_subject_names() -> dict:
    """What a person calls each subject a fact can be about.

    Off the last checks pass's registry (`_NAMES`, `_FACTS_CTX`), never a
    fetch of its own: the browser is asked on every keystroke of a search,
    and a subject nobody has named yet is shown as its id, which is honest.
    """
    names = {eid: str(row.get("name") or "")
             for eid, row in _NAMES.items() if isinstance(row, dict)}
    for area_id, name in (_FACTS_CTX.get("areas") or {}).items():
        names[f"area:{area_id}"] = str(name or area_id)
    return names


def _asked_before():
    """The house-book question behind a "<label>: <answer>" fact filed before
    facts kept it, and the answer: off the record of the question being
    answered. The row has to be what such an answer filed (the source that
    ending writes), the question about its label (its entity, or named in it),
    and the words the ones given that day."""
    answered: dict[str, list] = {}
    for entry in findings_store.settled_listing():
        words = fact_words.one_line(entry.get("note"))
        if entry.get("source") == house_book.SOURCE and words \
                and entry.get("kind") == "accepted":
            answered.setdefault(words, []).append(
                (float(entry.get("ts") or 0),
                 house_book.question_asked(entry.get("text")),
                 str(entry.get("entity_id") or "")))

    def of(row: dict) -> tuple[str, str] | None:
        if row.get("source") != findings_area.FINDING_VERBS["confirm"]["source"]:
            return None
        text = fact_words.one_line(row.get("text"))
        first = float(row.get("first_seen") or row.get("ts") or 0)
        found = [(asked, text[m.end():]) for m in re.finditer(": ", text)
                 for ts, asked, eid in answered.get(text[m.end():], ())
                 if abs(ts - first) < 86400 and (
                     eid == row.get("subject") if eid else
                     fact_words.names_one(asked, [text[:m.start()]]))]
        return found[0] if len(found) == 1 else None
    return of


def _turned_down():
    """The report behind words filed as "<thing>: the household said “…”.",
    where the record has the answer: a report about the fact's own thing, set
    aside as no problem that day with those very words as the reason. "All
    good" on its own does not say what is (#3253)."""
    ignored: dict[str, list] = {}
    for entry in findings_store.settled_listing():
        why = fact_words.one_line(entry.get("note")).rstrip(".").casefold()
        if why and entry.get("kind") == "ignored" and entry.get("entity_id"):
            ignored.setdefault(why, []).append(entry)

    def of(row: dict) -> str:
        words = fact_words.heard_words(row.get("text")).rstrip(".").casefold()
        if not words:
            return ""
        first = float(row.get("first_seen") or row.get("ts") or 0)
        found = {str(e.get("text") or "") for e in ignored.get(words, ())
                 if e["entity_id"] == row.get("subject")
                 and abs(float(e.get("ts") or 0) - first) < 86400}
        return found.pop() if len(found) == 1 else ""
    return of


def _facts_browse_payload(q) -> dict:
    def num(key, default):
        try:
            return int(q.get(key) or default)
        except (TypeError, ValueError):
            return default

    got = facts_store.browse(
        query=str(q.get("q") or q.get("query") or "")[:200],
        kind=str(q.get("kind") or "")[:16],
        source=str(q.get("source") or "")[:32],
        subject=str(q.get("subject") or "")[:1024],
        sort=str(q.get("sort") or "newest")[:16],
        offset=num("offset", 0), limit=num("limit", 50),
        names=_fact_subject_names(),
        subject_areas={eid: str(row.get("area") or "")
                       for eid, row in _NAMES.items()
                       if isinstance(row, dict) and row.get("area")},
        known_entities=frozenset(_NAMES), asked_of=_asked_before(),
        turned_down_of=_turned_down())
    known = run_sources.lookup([r.get("run_id") for r in got["facts"]
                                if r.get("run_id")])
    for row in got["facts"]:
        row["run_source"] = known.get(row.get("run_id") or "", "")
    return got


async def h_facts_browse(request: web.Request) -> web.Response:
    """Every fact brAIn holds, searchable and sortable — the Knowledge tab."""
    if request.query.get("ingest"):
        await asyncio.to_thread(resident_look_area._ingest_facts)
    return web.json_response(await asyncio.to_thread(
        _facts_browse_payload, request.query))


async def h_fact_forget(request: web.Request) -> web.Response:
    """Drop one fact. The document is not touched — a line already in
    memory.md is edited out of memory.md, beside the queue."""
    fact_id = request.match_info["id"]
    if not re.fullmatch(r"[0-9a-f]{8,64}", fact_id):
        raise web.HTTPBadRequest(text="not a fact id")
    gone = await asyncio.to_thread(facts_store.forget, fact_id)
    if not gone:
        raise web.HTTPNotFound(text="no such fact")
    return web.json_response({"ok": True, **await asyncio.to_thread(_facts_payload)})


async def h_habits(request: web.Request) -> web.Response:
    """One entity's habit — the shape, what keeps undoing it, whether
    anything already does it — off the three ledgers, in one answer."""
    entity_id = str(request.query.get("entity_id") or "").strip()
    if not entity_id:
        return web.json_response(await asyncio.to_thread(
            house_facts_area._habits_payload, time.time()))
    import ha_data  # noqa: PLC0415 — deferred, as every route that needs it

    if not ha_data.ENTITY_ID_RE.match(entity_id):
        raise web.HTTPBadRequest(text="not an entity id")

    def read() -> dict:
        tz, _name = baselines.house_timezone()
        ledger = routines.load()
        return habit_lookup.habit_of(
            entity_id, routine_rows=ledger.get("rows") or [],
            override_rows=override_ledger.load(),
            manual_rows=(manual_ledger.load().get("rows") or []),
            automated=ledger.get("automated") or {}, tz=tz, now=time.time())

    return web.json_response(await asyncio.to_thread(read))


SIMULATE_MAX_DAYS = 28


async def h_simulate(request: web.Request) -> web.Response:
    """When an automation WOULD have fired, and how that squares with what
    a person actually did — a replay, never a call. `simulate_automation`
    is the tool, and this is its one implementation: the same
    `_replay_config` the Replay button and the habit miner use, graded by
    `trials.evaluate` against the person ledger."""
    body = await _json_body(request)
    config = body.get("config")
    if not isinstance(config, dict):
        raise web.HTTPBadRequest(text="config must be an automation object")
    try:
        days = max(1, min(int(body.get("days") or 7), SIMULATE_MAX_DAYS))
    except (TypeError, ValueError):
        days = 7
    now = time.time()
    tz, _name = await asyncio.to_thread(baselines.house_timezone)
    import aiohttp  # noqa: PLC0415

    start = now - days * 86400
    try:
        async with aiohttp.ClientSession() as session:
            replay = await undo_area._replay_config(session, config, start, now, tz)
            if replay.get("refused"):
                return web.json_response({"days": days, "replay": replay,
                                          "refused": True})
            watched = sorted(shadow.entities_watched(config))
            history = await shadow.fetch_history(session, watched, start, now) \
                if watched else {}
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"days": days, "refused": True,
                                  "error": f"brAIn could not replay it: {exc}"})
    rows = (await asyncio.to_thread(routines.load)).get("rows") or []
    graded = await asyncio.to_thread(
        trials.evaluate, config, history, rows, start, now, tz, now)
    return web.json_response({"days": days, "replay": replay,
                              "against_you": graded})


def _consolidate_now() -> tuple[bool, str]:
    """Run one consolidation pass, synchronously, in a thread.

    The daemon does this daily (or early past 20 pending facts). The button
    exists because "I just taught it something, put it in the document"
    should not mean waiting until tomorrow. Same script, same checks — the
    consolidator stays the only writer of memory.md either way.
    """
    if not os.path.isfile(CONSOLIDATE_SCRIPT):
        return False, "the consolidator isn't installed in this image"
    try:
        proc = subprocess.Popen(
            ["bash", CONSOLIDATE_SCRIPT, "--once"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
            env={**os.environ, "HOME": engine.CLAUDE_HOME},
        )
    except OSError as exc:
        return False, f"could not run the consolidator: {exc}"

    # The pass's own [brain-memory] lines go to the add-on log as they are
    # written, exactly like the daemon's. They used to be captured into a
    # local variable and dropped on the floor unless the script exited
    # non-zero — while the failure the panel reported told you to go read
    # them in a log they had never reached. A pass can run for minutes, so
    # this streams rather than collecting: "consolidating 45 fact(s)..."
    # is worth having while it happens, not after.
    timed_out = threading.Event()

    def _kill() -> None:
        timed_out.set()
        proc.kill()

    killer = threading.Timer(CONSOLIDATE_TIMEOUT_S, _kill)
    killer.start()
    tail: list[str] = []
    try:
        for raw in proc.stdout or ():
            line = raw.rstrip()
            if not line:
                continue
            log.info("%s", line)
            tail.append(line)
            del tail[:-20]
        rc = proc.wait()
    finally:
        killer.cancel()
        if proc.stdout:
            proc.stdout.close()

    if timed_out.is_set():
        return False, f"consolidation passed its {CONSOLIDATE_TIMEOUT_S}s limit"
    if rc == CONSOLIDATE_BUSY_RC:
        return False, ("another consolidation is already running — "
                       + "give it a moment and press it again")
    if rc != 0:
        return False, (tail[-1][:300] if tail else
                       f"the consolidator exited {rc}")
    return True, ""


async def h_memory_state(request: web.Request) -> web.Response:
    """Just "is a pass running, and how did the last one go".

    The Memory tab polls while a pass is in flight, and it used to poll
    /api/knowledge — 19 KB of facts, hypotheses and the whole memory
    document, every 2.5 seconds, to find out whether a flag had flipped.
    This is the flag. The document is re-read once, when it changes.
    """
    return web.json_response({
        "memory_state": await asyncio.to_thread(_memory_state),
        "inbox_pending": await asyncio.to_thread(_inbox_pending),
    })


async def _consolidate_task() -> None:
    """One pass, in the background, reporting through MEMORY_STATE.

    What we report is what the queue actually did, not what we asked it to
    do: the consolidator leaves the inbox pending on every failure it can
    detect, and some of those failures still exit 0. Counting the queue
    either side of the pass is the only honest measure of "filed".
    """
    before = await asyncio.to_thread(_inbox_pending)
    try:
        ok, error = await asyncio.to_thread(_consolidate_now)
        after = await asyncio.to_thread(_inbox_pending)
        drained = max(0, before - after)
        if ok and before and not drained:
            ok, error = False, (
                "the consolidator finished but the queue didn't move — see "
                + "the add-on log's [brain-memory] lines for why it kept "
                + "the facts")
        if not ok:
            log.warning("consolidation failed: %s", error)
        MEMORY_STATE.update(error="" if ok else (error or "consolidation failed"),
                            filed=drained)
    except Exception as exc:                       # never leave it "merging"
        log.exception("consolidation crashed")
        MEMORY_STATE.update(error=str(exc), filed=0)
    finally:
        MEMORY_STATE.update(merging=False, done_at=int(time.time()))


# -- memory clean-up: what brAIn knows that is wrong, useless or an error ----

async def _run_memory_cleanup() -> None:
    document = await asyncio.to_thread(_read_shared_memory)
    facts = await asyncio.to_thread(facts_store.export_rows)
    dig = memory_cleanup.digest(document, facts)
    state = maintainer_area.MAINT_STATE["memory_cleanup"]
    if not dig["doc"] and not dig["facts"]:
        await asyncio.to_thread(memory_cleanup.save, {"rows": []})
        state["last_note"] = "brAIn has nothing in memory to review yet."
        return
    result = await _claude(
        engine.run_analyst, memory_cleanup.frame(dig), memory_cleanup.SYSTEM,
        "", memory_cleanup.TIMEOUT_S, 40, "maintenance",
        job=memory_cleanup.JOB, schema=memory_cleanup.SCHEMA,
        priority=run_queue.PRESS)
    if not result.get("ok"):
        raise RuntimeError(str(result.get("error") or "no reply"))
    answer = _answer(result)
    if answer is None:
        raise RuntimeError("the reply could not be read")
    parsed = memory_cleanup.parse(answer, dig)
    # Plan section 0: wrong, duplicate and stale removals apply at once, as
    # one checked, undoable memory version; the rest wait for a press.
    # ...and only while ⚙ › Features › Learning loop is on: applying a
    # removal unasked is brAIn changing what it knows (plan 2.1). Off, every
    # row waits for a press.
    applied = (await asyncio.to_thread(memory_cleanup.auto_apply, parsed, dig,
                                       script=CONSOLIDATE_SCRIPT)
               if await asyncio.to_thread(features.learning_on) else [])
    await asyncio.to_thread(memory_cleanup.save, parsed, run_id=maintainer_area._run_id(result))
    state["last_note"] = memory_cleanup.note(len(parsed["rows"]), applied)


def _memory_cleanup_payload() -> dict:
    data = memory_cleanup.load()
    return {**maintainer_area._maint_status("memory_cleanup"), "proposal": data["proposal"],
            "unreadable": data["unreadable"],
            "reasons": memory_cleanup.REASON_WORDS}


async def h_memory_cleanup(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_memory_cleanup_payload))


async def h_memory_cleanup_run(request: web.Request) -> web.Response:
    """Start a review of memory. Started, not awaited — it reads the house."""
    excuse = maintainer_area._maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)
    started = maintainer_area._maint_start("memory_cleanup", _run_memory_cleanup)
    return web.json_response({**await asyncio.to_thread(_memory_cleanup_payload),
                              "started": started})


# The consolidation tasks a press started, held so they are not collected
# mid-run. A module set rather than an app key: the app is frozen by the
# time a request arrives, and aiohttp warns on every write to a started one.
_CONSOLIDATIONS: set = set()


async def h_memory_cleanup_apply(request: web.Request) -> web.Response:
    """Remove the ticked lines: facts from the store at once, document lines
    as `FORGET:` requests the consolidator carries out — it stays the one
    writer of memory.md — with a pass started so it happens now."""
    body = await _json_body(request)
    ids = [str(i) for i in (body.get("ids") or []) if isinstance(i, str)]
    ids = ids[:memory_cleanup.MAX_ROWS]
    taken = await asyncio.to_thread(memory_cleanup.take, ids)
    if not taken:
        raise web.HTTPConflict(text="Nothing ticked is still on the list.")
    fact_ids = [r["id"].split(":", 1)[1] for r in taken if r["kind"] == "fact"]
    lines = [r["text"] for r in taken if r["kind"] == "doc"]
    removed = await asyncio.to_thread(facts_store.forget_ids, fact_ids) if fact_ids else 0
    for text in lines:
        await asyncio.to_thread(_queue_memory_fact,
                                memory_cleanup.forget_line(text), "cleanup")
    started = False
    if lines and not (MEMORY_STATE.get("merging")
                      or await asyncio.to_thread(_consolidation_running)):
        MEMORY_STATE.update(merging=True, error="", filed=0)
        task = asyncio.create_task(_consolidate_task())
        _CONSOLIDATIONS.add(task)
        task.add_done_callback(_CONSOLIDATIONS.discard)
        started = True
    log.info("memory clean-up: %d fact(s) removed, %d document line(s) "
             "queued to forget", removed, len(lines))
    return web.json_response({
        **await asyncio.to_thread(_memory_cleanup_payload),
        "result": {"facts": removed, "lines": len(lines),
                   "consolidating": started}})


async def h_memory_cleanup_discard(request: web.Request) -> web.Response:
    await asyncio.to_thread(memory_cleanup.discard)
    return web.json_response(await asyncio.to_thread(_memory_cleanup_payload))


async def h_memory_consolidate(request: web.Request) -> web.Response:
    """Fold the inbox into memory.md now, rather than at the next pass.

    Started, not awaited. A pass rewrites the whole document with a Claude
    call behind it and can legitimately run for minutes; holding the POST
    open for that meant the button's request timed out (a 502 in the log,
    an unexplained "could not file it" on screen) while the pass it started
    carried on invisibly. The tab already knows how to render a pass in
    flight — ``memory_state.running`` is the lock itself — so the honest
    answer here is "it's going", and the result arrives the same way the
    daemon's own passes do.
    """
    if MEMORY_STATE.get("merging") or await asyncio.to_thread(_consolidation_running):
        return web.json_response({"started": False, "running": True,
                                  "inbox_pending": await asyncio.to_thread(_inbox_pending)})
    MEMORY_STATE.update(merging=True, error="", filed=0)
    task = asyncio.create_task(_consolidate_task())
    _CONSOLIDATIONS.add(task)
    task.add_done_callback(_CONSOLIDATIONS.discard)
    return web.json_response({
        "started": True, "running": True,
        "inbox_pending": await asyncio.to_thread(_inbox_pending),
    })


# Both answers come back with the whole Findings payload, like every button
# on that tab: the guesses live in the same list now, and a reply that only
# said "confirmed" would leave the list to be re-fetched to find out what it
# looks like afterwards.

async def h_hypothesis_confirm(request: web.Request) -> web.Response:
    """Yes. The claim is the durable part, so it is queued as a plain memory
    fact and the guess itself is settled — no Q/A pair is kept anywhere."""
    try:
        ts = int(request.match_info["ts"])
    except ValueError:
        raise web.HTTPBadRequest(text="bad hypothesis id")
    payload = await _answer_hypothesis(ts, "confirm")
    if payload is None:
        raise checks_area._gone(f"h:{ts}")
    return web.json_response(payload)


async def _answer_hypothesis(ts: int, verb: str, note: str = "",
                             late: bool = False) -> dict | None:
    """Confirm or reject a guess, wherever the press came from.

    `_end_finding`'s rule, one store over: the Findings tab's Yes/No and a
    question case's *Do it*/*Wrong* are the same two endings, and a second
    implementation would be one press teaching brAIn two different things.
    None for a guess that is not being asked, which is a 404 to whoever
    asked. ``late`` is an answer written while it was (`hypotheses.
    _answerable`).
    """
    if verb == "confirm":
        settled = await asyncio.to_thread(hypotheses.confirm, ts, late)
        if not settled:
            return None
        # Always a statement, whatever the guess was worded as, and nothing
        # for an old one that states nothing (`fact_words.statement`).
        fact = settled["fact"]
        if fact:
            await _submit_memory(fact, source="confirmed",
                                 subject=settled.get("subject") or "",
                                 settles=settled["text"])
        payload = await asyncio.to_thread(findings_area._findings_payload)
        payload["undo"] = undo_store.record("hypothesis", ts=ts,
                                            fact=fact,
                                            fact_source="confirmed")
        return payload

    if verb == "not_applicable":
        # Dismiss: closed with no answer. No memory line, no dead end (it
        # corrects nothing) and no ask-history entry; the queue keeps the
        # guess under its own status so it is not proposed again
        # (`hypotheses.propose`).
        settled = await asyncio.to_thread(hypotheses.not_applicable, ts)
        if not settled:
            return None
        payload = await asyncio.to_thread(findings_area._findings_payload)
        payload["undo"] = undo_store.record("hypothesis", ts=ts, fact="",
                                            fact_source="")
        return payload

    if status_area._note_by() == note_author.BRAIN:
        note = ""   # a run's own words are not the household's reason

    def settle() -> dict | None:
        done = hypotheses.reject(ts, note=note, late=late)
        if done:
            entry = knowledge_store.record_question(done["text"])
            if entry:
                knowledge_store.dismiss_question(entry["ts"])
        return done

    settled = await asyncio.to_thread(settle)
    if not settled:
        return None
    fact = ""
    if note:
        fact = (f'brAIn guessed: "{settled["text"]}". The homeowner says that '
                f"is wrong, because: {note}")
        await _submit_memory(fact, source="correction",
                             subject=settled.get("subject") or "")
    payload = await asyncio.to_thread(findings_area._findings_payload)
    # `question` is the ledger entry reject() also wrote, so undo can retire
    # the dead-end record too rather than leaving the claim un-askable.
    payload["undo"] = undo_store.record("hypothesis", ts=ts, fact=fact,
                                        fact_source="correction",
                                        question=settled["text"])
    return payload


async def h_hypothesis_reject(request: web.Request) -> web.Response:
    """No. Recorded as a dead end so the same line of inquiry is not
    revisited — that is the one part of the queue worth showing the model.

    The optional note is the same offer the Findings cards make, for the
    same reason: "no" retires one guess, and "no, that fridge is a beer
    fridge and it cycles all night" is a fact about the house that retires
    the next three. It goes to the consolidator as a correction, which is
    what decides whether there is anything durable in it.
    """
    try:
        ts = int(request.match_info["ts"])
    except ValueError:
        raise web.HTTPBadRequest(text="bad hypothesis id")
    body = await _json_body(request)
    note = str((body or {}).get("note") or "").strip()[:findings_store.MAX_NOTE]
    payload = await _answer_hypothesis(ts, "reject", note)
    if payload is None:
        raise checks_area._gone(f"h:{ts}")
    return web.json_response(payload)


def _already_taught(text: str) -> bool:
    """The document has this as a line of its own AND the facts store still
    hands it to runs. Words somewhere inside a line are not it ("it is not
    true that the hall sensor is broken"), an `(unverified)` line is what a
    person's own words confirm, and a fact taken out of the store with its
    bin is one teaching it again has to bring back."""
    key = knowledge_store.normalize(text)
    if not key:
        return False
    if not any(key == knowledge_store.normalize(
                   memory_history._OBSERVED.sub("", line))
               for line in memory_history.fact_lines(_read_shared_memory())):
        return False
    now = time.time()
    return any(knowledge_store.normalize(row.get("text")) == key
               for row in facts_store._load()
               if not facts_store._expired(row, now))


async def h_knowledge_fact_add(request: web.Request) -> web.Response:
    """Teach a fact from the panel. A taught fact's home is the memory
    DOCUMENT — Claude merges it into memory.md, so it shows up exactly once,
    in the markdown. It is deliberately NOT stored in the facts ledger (that
    stays reserved for what the analyst discovered on its own); the merge
    task guarantees the fact lands in the document even when Claude is
    unreachable."""
    body = await request.json()
    text = str(body.get("text") or "").strip()
    if not text:
        raise web.HTTPBadRequest(text="fact text required")
    if len(text) > knowledge_store.MAX_TEXT_CHARS:
        raise web.HTTPBadRequest(
            text=f"fact too long (max {knowledge_store.MAX_TEXT_CHARS} chars)")
    if await asyncio.to_thread(_already_taught, text):
        return web.json_response({"added": False, "queued": False})
    await asyncio.to_thread(chat_context_area._typed_on_the_page, request, text)
    await _submit_memory(text, source="panel")
    return web.json_response({"added": True, "queued": True})


async def h_memory_put(request: web.Request) -> web.Response:
    """Save a manual edit of the memory file from the panel.

    ``base`` is the document the edit started from. When it is no longer
    what is on disk — a pass filed facts while the box was open — nothing is
    written and the answer is a 409: saving over it dropped those facts from
    the document and, at the reconcile below, from every run."""
    body = await request.json()
    text = body.get("text")
    base = body.get("base")
    if not isinstance(text, str):
        raise web.HTTPBadRequest(text="text must be a string")
    if len(text) > MAX_MEMORY_CHARS:
        raise web.HTTPBadRequest(text=f"memory too large (max {MAX_MEMORY_CHARS} chars)")

    def save() -> bool:
        if isinstance(base, str) and _read_shared_memory() != base:
            return False
        _write_shared_memory(text)
        return True

    try:
        saved = await asyncio.to_thread(save)
    except OSError as exc:
        # An OSError's text carries the errno and the path it was writing,
        # which says where the add-on keeps its files and nothing the user
        # can act on. The log is the right place for both.
        log.warning("memory write failed: %s", exc)
        raise web.HTTPInternalServerError(text="could not write memory file")
    if not saved:
        raise web.HTTPConflict(text="memory changed while you were editing")
    # A line deleted here is a fact somebody wants gone, and the facts
    # store — what most runs read — would otherwise go on asserting it
    # until the minute tick noticed. Now, while the person is looking.
    await asyncio.to_thread(resident_look_area._reconcile_facts, True, True)
    return web.json_response({"saved": True})


# What an export IS: the durable knowledge, portable. The memory document,
# the findings work list, the settled ledger, the facts ledger and the
# facts store are the five things a rebuilt or second install cannot
# rediscover cheaply — the rest (inbox, hypotheses, questions) is in-flight
# dialogue state that will regenerate, and exporting state that import
# ignores just invites people to expect it back. The facts store came
# last and was missed: it is where a Wrong press's RULE lives, so an export
# without it moved every correction's wording and none of its effect.
EXPORT_VERSION = 1
# The largest export read back: a full facts store is several megabytes, so
# this route has its own cap and the app's 1 MiB stands for the rest.
MEMORY_IMPORT_MAX_BYTES = 16 * 1024 * 1024


def _export_payload() -> dict:
    return {
        "brain_export": EXPORT_VERSION,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "memory_md": _read_shared_memory(),
        "findings": findings_store.list_all(),
        "settled": findings_store.settled_listing(),
        "knowledge_facts": knowledge_store.list_facts(),
        # A key an older import does not read is a key it ignores, which
        # is why this is additive rather than a new EXPORT_VERSION.
        "facts": facts_store.export_rows(),
    }


async def h_memory_export(request: web.Request) -> web.Response:
    """Everything brAIn has learned about this home, as one portable file."""
    payload = await asyncio.to_thread(_export_payload)
    stamp = time.strftime("%Y-%m-%d")
    return web.json_response(payload, headers={
        "Content-Disposition":
            f'attachment; filename="brain-export-{stamp}.json"',
    })


async def h_memory_import(request: web.Request) -> web.Response:
    """Fold an exported file back in — a migration, not a sync.

    The ledgers MERGE (existing entries always win, so an answer given on
    this install is never undone by an import), while the memory document
    REPLACES — there is no honest textual merge of two markdown documents,
    so it is written only when the local one is effectively empty or the
    caller explicitly said replace. Everything reported back by count, so
    the CLI can say what actually happened rather than "imported".
    """
    raw = bytearray()
    async for chunk in request.content.iter_chunked(1 << 16):
        raw += chunk
        if len(raw) > MEMORY_IMPORT_MAX_BYTES:
            raise web.HTTPRequestEntityTooLarge(
                max_size=MEMORY_IMPORT_MAX_BYTES, actual_size=len(raw))
    try:
        body = json.loads(raw)
    except ValueError:
        raise web.HTTPBadRequest(text="that file is not valid JSON")
    if not isinstance(body, dict) or "brain_export" not in body:
        raise web.HTTPBadRequest(
            text="not a brAIn export (missing brain_export marker)")
    if int(body.get("brain_export") or 0) > EXPORT_VERSION:
        raise web.HTTPBadRequest(
            text="this export is from a newer brAIn — update the add-on first")
    memory_md = body.get("memory_md")
    if memory_md is not None and not isinstance(memory_md, str):
        raise web.HTTPBadRequest(text="memory_md must be a string")
    if memory_md and len(memory_md) > MAX_MEMORY_CHARS:
        raise web.HTTPBadRequest(
            text=f"memory too large (max {MAX_MEMORY_CHARS} chars)")
    replace = bool(body.get("replace_memory"))

    def fold() -> dict:
        result = {"memory": "kept"}
        if memory_md and memory_md.strip():
            # "Effectively empty" covers the fresh-install template case a
            # migration actually is (headings and comments, no facts);
            # anything with content needs the flag.
            if replace or not memory_history.fact_lines(_read_shared_memory()):
                _write_shared_memory(memory_md)
                result["memory"] = "replaced"
        rows = body.get("findings")
        settled = body.get("settled")
        facts = body.get("knowledge_facts")
        result["findings"] = findings_store.merge_rows(
            rows if isinstance(rows, list) else [])
        result["settled"] = findings_store.merge_settled(
            settled if isinstance(settled, list) else [])
        added = 0
        for fact in (facts if isinstance(facts, list) else []):
            if not isinstance(fact, dict):
                continue
            _, created = knowledge_store.add_fact(
                str(fact.get("text") or ""),
                source=str(fact.get("source") or "import"),
                category=str(fact.get("category") or ""))
            added += int(created)
        result["knowledge_facts"] = added
        stored = body.get("facts")
        result["facts"] = facts_store.merge_rows(
            stored if isinstance(stored, list) else [])
        return result

    result = await asyncio.to_thread(fold)
    log.info("import: memory %s, %d finding(s), %d settled, %d fact(s), "
             "%d stored fact(s) and rule(s)",
             result["memory"], result["findings"], result["settled"],
             result["knowledge_facts"], result["facts"])
    return web.json_response(result)


async def h_inbox_delete(request: web.Request) -> web.Response:
    """Drop a fact from the filing queue before it reaches the document.

    Nothing is queued for removal afterwards, and that is the whole point of
    acting on the queue rather than on the ledger: a line still in the inbox
    has never been filed, so there is nothing in memory.md to forget. The
    old ✕ deleted a ledger entry and asked the consolidator to strike the
    text from a document that, more often than not, had never held it.
    """
    item_id = request.match_info["id"]

    def drop() -> tuple[bool, list[dict], int]:
        ok = _drop_from_inbox(item_id)
        return ok, _inbox_items(), _inbox_pending()

    ok, inbox, pending = await asyncio.to_thread(drop)
    if not ok:
        raise web.HTTPNotFound(text="nothing waiting under that")
    return web.json_response({"deleted": item_id, "inbox": inbox,
                              "inbox_pending": pending})


def routes(app: web.Application) -> None:
    app.router.add_put("/api/card/{id}/tags", h_card_tags_put)
    # brAIn's own knowledge cards. Not insights: no schedule, no
    # category, and they never appear on the Insights tab.
    app.router.add_get("/api/knowledge/cards", h_knowledge_cards)
    app.router.add_get("/api/knowledge/card/{card_id}", h_knowledge_card)
    app.router.add_post("/api/knowledge/card/{card_id}/refresh",
                        h_knowledge_card_refresh)
    app.router.add_get("/api/knowledge", h_knowledge)
    app.router.add_get("/api/facts", h_facts)
    app.router.add_get("/api/facts/browse", h_facts_browse)
    app.router.add_post("/api/fact/{id}/forget", h_fact_forget)
    app.router.add_get("/api/habits", h_habits)
    app.router.add_post("/api/simulate", h_simulate)
    app.router.add_post("/api/hypothesis/{ts}/confirm", h_hypothesis_confirm)
    app.router.add_post("/api/hypothesis/{ts}/reject", h_hypothesis_reject)
    app.router.add_put("/api/memory", h_memory_put)
    app.router.add_post("/api/memory/consolidate", h_memory_consolidate)
    app.router.add_get("/api/memory/state", h_memory_state)
    app.router.add_get("/api/memory/export", h_memory_export)
    app.router.add_post("/api/memory/import", h_memory_import)
    app.router.add_post("/api/knowledge/fact", h_knowledge_fact_add)
    app.router.add_delete("/api/memory/inbox/{id}", h_inbox_delete)
