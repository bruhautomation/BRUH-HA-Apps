"""brAIn's notes over the wire, and the question a note may ask.

A note's question is one ordinary question brAIn asks
(`findings_store.as_asked`): it stands under Questions for you as well, is
counted once and is answered through the route that answers those. The note
keeps the question's words and nothing else, so what became of it is read
where the answer is kept, wherever it was given and after an Undo.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
import re

from aiohttp import web

import answers
import closed_matters
import fact_words
import findings_store
import notes_store
import numfmt
import run_queue
import settings_store
import undo_store

import areas.closed_text as closed_text_area
from areas.common import _json_body

log = logging.getLogger("brain")

# Who a note's question is filed by.
SOURCE = "note"
SOURCE_TITLE = "A question on a note"

# The answers a writer offers after its closing question: "... (Yes / No)".
_OFFERED = re.compile(r"\s*\(([^()]+)\)[.\s]*$")
_BLANK_LINE = re.compile(r"\n[ \t]*\n")
# A line markdown draws as something other than a sentence: a heading, a
# quote, a list, a table, code, a link.
_NOT_PROSE = re.compile(r"\s*(?:[#>|+*-]|\d+[.)])\s|\s*(?:```|~~~|\|)|\t| {4}|.*\]\(")


def closing_question(body: str) -> tuple[str, str, list[str]]:
    """``body`` less its last paragraph when that asks something, the
    paragraph, and the answers offered after it; else the body whole and no
    question. A paragraph is taken whole, because where a sentence starts
    inside one is a guess ("Dr. Alex", "No. 2", "approx. 3"), and a wrong
    one keeps half of it in the note and asks the other half."""
    body = str(body or "").strip()
    whole = (body, "", [])
    breaks = list(_BLANK_LINE.finditer(body))
    if not breaks:
        return whole
    rest, words, offered = body[:breaks[-1].start()], body[breaks[-1].end():], []
    found = _OFFERED.search(words)
    if found and "/" in found.group(1):
        words = words[:found.start()]
        offered = [fact_words.one_line(x) for x in found.group(1).split("/")]
        if answers.clean_options(offered) != offered:
            return whole
    if not fact_words.asks(words) \
            or any(_NOT_PROSE.match(line) for line in words.splitlines()) \
            or len(words.split()) <= fact_words.TAG_WORDS:
        return whole
    return rest.rstrip(), fact_words.one_line(words), offered


def ask(question: str, options=(), *, title: str) -> dict | None:
    """File ``question`` as one brAIn asks, for a note to carry: its
    ``text``, and the ``row`` filed for it, or None for one already asked or
    answered. None when it cannot be asked: it stays in the note's words."""
    question = fact_words.one_line(question)
    if not question or len(question) > findings_store.MAX_TEXT \
            or SOURCE in settings_store.muted():
        return None
    row = findings_store.add_case({
        "text": question, "claim": question, "kind": "question", "asked": True,
        "answer_options": answers.clean_options(options),
        "detail": f"Asked on the note “{fact_words.one_line(title)}”.",
        "severity": "info", "fixable": False,
        "source": SOURCE, "source_title": SOURCE_TITLE})
    if row:
        return {"text": row["text"], "row": row["ts"]}
    if _now([question])[0]["state"] == "gone":
        return None
    return {"text": question, "row": None}


def ask_closing(body: str, *, title: str) -> tuple[str, dict | None]:
    """``body`` and the question it closed on, asked. Together they say what
    the body said: a question that cannot be asked stays in it."""
    rest, question, options = closing_question(body)
    asked = ask(question, options, title=title) if question else None
    return (rest, asked) if asked else (body, None)


def keep(title: str, body: str, *, question: dict | None = None, **fields) -> dict | None:
    """Keep a note with the question it asks. A question filed for a note
    that could not be kept is taken back with it."""
    note = notes_store.add(
        title, body, question=question["text"] if question else "", **fields)
    if note is None and question and question["row"]:
        findings_store.remove(question["row"])
    return note


def _now(questions: list[str]) -> list[dict]:
    """Each question as it stands: ``open`` with the answers it offers,
    ``answered`` with what was said (nothing, for an ending with no words),
    ``not_applicable``, or ``gone``."""
    live = {findings_store.normalize(r["text"]): r
            for r in findings_store.list_all() if r.get("asked") is True}
    ended = {e.get("key"): e for e in findings_store.settled_listing()}
    out = []
    for question in questions:
        key = findings_store.normalize(question)
        row, end = live.get(key), ended.get(key)
        if row:
            now = {"state": "open", "ts": row["ts"],
                   "options": row.get("answer_options") or []}
        elif end is None:
            now = {"state": "gone"}
        elif end.get("kind") == "not_applicable":
            now = {"state": "not_applicable"}
        else:
            now = {"state": "answered", "answer": end.get("note") or ""}
        out.append({"text": question, **now})
    return out


def _js(text: str) -> int:
    """How long the page counts ``text`` as: an emoji is two there."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _settled(notes: list[dict]) -> None:
    """On each note, the sentences about something the household closed after
    it was written: ``settled`` is ``[[start, end, words]]`` into its body.
    Worked out as it is read, so the note keeps its words and Restore takes
    the mark away. A note that cannot be read against the answers has none."""
    try:
        closed = closed_text_area.closed_now(muted=())
        last = max((m["at"] for m in closed.matters), default=0)
        for note in notes:
            if note["at"] >= last:
                continue
            body, marks = note["body"], []
            for start, end, _line in closed_matters.sentences(body):
                said = body[start:end].rstrip()
                m = closed.settled(said, note["at"])
                if m:
                    marks.append([_js(body[:start]), _js(body[:start] + said),
                                  f"Settled: you closed this on {numfmt.day(m['at'])}"])
            if marks:
                note["settled"] = marks
    except Exception as exc:  # noqa: BLE001 — a mark on a note, not the note
        log.warning("could not read the notes against what is closed: %s", exc)


def listing() -> dict:
    """The notes (`notes_store.listing`), each question as it stands and each
    sentence closed since marked."""
    data = notes_store.listing()
    _settled(data["notes"])
    asking = [n for n in data["notes"] if n.get("question")]
    if asking:
        for note, now in zip(asking, _now([n["question"] for n in asking])):
            note["question"] = now
    return data


async def h_notes(request: web.Request) -> web.Response:
    """brAIn's notes, newest first, and how many are new."""
    return web.json_response(await asyncio.to_thread(listing))


def _wanted(body: dict) -> tuple[str, str, str, list]:
    """The title, body, question and answers in ``body``, checked."""
    title, text = body.get("title"), body.get("body")
    question, options = body.get("ask") or "", body.get("options") or []
    if not isinstance(title, str) or not isinstance(text, str) \
            or not title.strip() or not text.strip():
        raise web.HTTPBadRequest(text="send {title, body} as text")
    if not isinstance(question, str) or not isinstance(options, list):
        raise web.HTTPBadRequest(text="ask is text and options is a list")
    question = fact_words.one_line(question)
    if question and not fact_words.asks(question):
        raise web.HTTPBadRequest(text="a question ends with a question mark")
    if len(question) > findings_store.MAX_TEXT:
        raise web.HTTPBadRequest(
            text=f"keep the question under {findings_store.MAX_TEXT} characters")
    if options and (not question or answers.clean_options(options) != options):
        raise web.HTTPBadRequest(
            text=f"options are up to {answers.MAX_OPTIONS} different short "
                 "answers to the question you ask")
    return title, text, question, options


async def _open_words(title: str, text: str, question: str, options: list) -> tuple:
    """Those words less what the household has closed, and how many
    sentences that was: a note is brAIn's own writing, and whoever wrote it
    is told."""
    (title, text, question, *options), left_out = await closed_text_area.cleaned(
        [title, text, question, *options], source="maintenance",
        priority=run_queue.PRESS)
    if not text.strip():
        raise web.HTTPConflict(
            text="everything in it is about something the household has "
                 "closed. If they want it raised again, Restore in "
                 "History › Ignored or Snoozed opens it.")
    return title if title.strip() else "A note", text, question, options, left_out


def _apart(text: str, question: str) -> str:
    """The body without ``question``, where it closed on asking it too."""
    rest, closing, _offered = closing_question(text)
    same = findings_store.normalize(closing) == findings_store.normalize(question)
    return rest if same else text.rstrip()


def _said(note: dict) -> dict:
    """The note with its question as it stands."""
    return {**note, "question": _now([note["question"]])[0]} if note.get("question") else note


async def h_notes_add(request: web.Request) -> web.Response:
    """POST {title, body, ask?, options?, written?}: keep a note in Insights › Notes.
    The one writer a conversation has (`brain note`, which every agent's
    CLAUDE.md lists), through the same store the weekly report writes, so a
    note an agent leaves sits in the running list with every earlier one.
    Always a plain note: only the weekly run leaves a weekly one. No push:
    the Notes count says it is there.
    ``written`` is the day (YYYY-MM-DD) a note put in later was written."""
    body = await _json_body(request)
    wanted = _wanted(body)
    written = body.get("written") or ""
    if written and (notes_store.day(written) is None
                    or notes_store.day(written) > datetime.date.today()):
        raise web.HTTPBadRequest(
            text="written is the day it was written, as YYYY-MM-DD, not a later one")
    title, text, question, options, left_out = await _open_words(*wanted)

    def store():
        words, asked = text.rstrip(), None
        if question.strip():
            words = _apart(text, question)
            asked = ask(question, options, title=title)
            if asked is None:
                words += "\n\n" + question
        note = keep(title, words, question=asked, kind="note", written=written)
        return note and _said(note)

    note = await asyncio.to_thread(store)
    if note is None:
        raise web.HTTPInternalServerError(text="the note could not be kept")
    return web.json_response({"ok": True, "note": note, "left_out": left_out})


def _readable() -> None:
    """Refuse to answer about a note while no note can be read."""
    if notes_store.unreadable():
        raise web.HTTPInternalServerError(
            text="the notes file could not be read, so nothing was changed")


def _find(note_id: str) -> dict:
    _readable()
    note = next((n for n in notes_store.listing()["notes"] if n["id"] == note_id), None)
    if note is None:
        raise web.HTTPNotFound(text="there is no note with that id")
    return note


def _take_back(note: dict) -> dict | None:
    """The note's question off Needs you, where it is still open there and no
    other note asks it. The row, to be put back with the note."""
    key = findings_store.normalize(note.get("question") or "")
    if not key or any(findings_store.normalize(n.get("question") or "") == key
                      for n in notes_store.listing()["notes"] if n["id"] != note["id"]):
        return None
    row = next((r for r in findings_store.list_all() if r.get("asked") is True
                and r.get("source") == SOURCE
                and findings_store.normalize(r["text"]) == key), None)
    return row if row and findings_store.remove(row["ts"]) else None


def _with_question(note: dict, change):
    """``change(row)`` with the note's open question taken back first. It is
    put back when the change is not made."""
    row = _take_back(note)
    done = None
    try:
        done = change(row)
    except OSError as exc:
        raise web.HTTPInternalServerError(
            text=f"the note could not be changed: {exc}") from exc
    finally:
        if done is None and row:
            findings_store.restore(row)
    return done


async def h_note_replace(request: web.Request) -> web.Response:
    """POST {title, body, ask?, options?}: correct a note. It keeps its id,
    its place and its date, and its question too unless ``ask`` is sent (an
    empty one takes the question off). What it said before is kept, and
    `/restore` puts it back."""
    body = await _json_body(request)
    wanted = _wanted(body)
    if body.get("written"):
        raise web.HTTPBadRequest(text="a corrected note keeps its date")
    old = await asyncio.to_thread(_find, request.match_info["id"])
    title, text, question, options, left_out = await _open_words(*wanted)

    def store():
        kept = old.get("question") or ""
        same = "ask" not in body or (question and not options and
                                     findings_store.normalize(question)
                                     == findings_store.normalize(kept))
        if same:
            try:
                note = notes_store.replace(old["id"], title, _apart(text, kept) if kept else text,
                                           question=kept)
            except OSError as exc:
                raise web.HTTPInternalServerError(
                    text=f"the note could not be changed: {exc}") from exc
            return note and _said(note)

        def change(row):
            words, asked = text, None
            if question.strip():
                words = _apart(text, question)
                asked = ask(question, options, title=title)
                if asked is None:
                    words += "\n\n" + question
            note = None
            try:
                note = notes_store.replace(old["id"], title, words, row=row,
                                           question=asked["text"] if asked else "")
            finally:
                if note is None and asked and asked["row"]:
                    findings_store.remove(asked["row"])
            return note
        note = _with_question(old, change)
        return note and _said(note)

    note = await asyncio.to_thread(store)
    if note is None:
        raise web.HTTPNotFound(text="there is no note with that id")
    return web.json_response({"ok": True, "note": note, "left_out": left_out})


async def h_note_remove(request: web.Request) -> web.Response:
    """Take a note off the list, with its question where that is still open.
    It is kept, and `/restore` or the answer's ``undo`` puts it back."""
    def store():
        old = _find(request.match_info["id"])
        return _with_question(old, lambda row: notes_store.remove(old["id"], row=row))

    note = await asyncio.to_thread(store)
    if note is None:
        raise web.HTTPNotFound(text="there is no note with that id")
    return web.json_response({
        "ok": True, "note": note, "undo": undo_store.record("note", id=note["id"]),
        **await asyncio.to_thread(listing)})


def put_back(note_id: str, *, removed: bool = False) -> dict | None:
    """Undo the last change to a note, its question with it. None when
    nothing earlier is kept. Raises OSError when it could not be done."""
    if notes_store.unreadable():
        raise OSError("the notes file could not be read")
    now = next((n for n in notes_store.listing()["notes"] if n["id"] == note_id), None)
    if now is not None and removed:
        return None
    row = _take_back(now) if now else None
    back = None
    try:
        back = notes_store.restore(note_id, removed=removed, row=row)
    finally:
        if back is None and row:
            findings_store.restore(row)
    if back is None:
        return None
    asks = findings_store.normalize(back["note"].get("question") or "")
    again = next((r for r in (back["row"], row)
                  if r and findings_store.normalize(r["text"]) == asks), None)
    # One answered in the meantime, on another note or in Needs you, is not
    # asked twice.
    if again and _now([again["text"]])[0]["state"] == "gone":
        findings_store.restore(again)
    return _said(back["note"])


async def h_note_restore(request: web.Request) -> web.Response:
    """Put back what a corrected or removed note said before."""
    try:
        note = await asyncio.to_thread(put_back, request.match_info["id"])
    except OSError as exc:
        raise web.HTTPInternalServerError(
            text=f"the note could not be put back: {exc}") from exc
    if note is None:
        raise web.HTTPNotFound(text="nothing earlier is kept for that id")
    return web.json_response({"ok": True, "note": note})


async def h_notes_seen(request: web.Request) -> web.Response:
    """The Notes pane was opened: what is there is no longer new."""
    await asyncio.to_thread(notes_store.mark_seen)
    return web.json_response(await asyncio.to_thread(listing))


def routes(app: web.Application) -> None:
    app.router.add_get("/api/notes", h_notes)
    app.router.add_post("/api/notes", h_notes_add)
    app.router.add_post("/api/notes/seen", h_notes_seen)
    app.router.add_post("/api/notes/{id:n[0-9]+}", h_note_replace)
    app.router.add_post("/api/notes/{id:n[0-9]+}/remove", h_note_remove)
    app.router.add_post("/api/notes/{id:n[0-9]+}/restore", h_note_restore)
