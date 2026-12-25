"""The chat: sending, streaming, pictures, handing over to the terminal."""
from __future__ import annotations

import asyncio
import json
import logging
import re

from aiohttp import web

import chat_pictures
import chat_session
import cli_commands
import conversations
import dictation
import engine
import run_sources
import settings_store
import textclip
import undo_store

import areas.chat_context as chat_context_area
import areas.voice as voice_area
from areas.options import eff_chat_model, eff_model, eff_skip_permissions
from areas.common import _claude, _json_body, _refusal

log = logging.getLogger("brain")


def _chat_registry() -> "chat_session.SessionRegistry":
    """The registry, told which model a session spawned now should run.

    Same refresh as ``_chat``'s and for the same reason: a conversation
    opened from the rail must run the model the chat is set to, not the one
    the environment named at boot.
    """
    registry = chat_session.registry()
    registry.model = eff_chat_model()
    registry.skip_permissions = eff_skip_permissions()
    registry.on_reply = _title_after_reply
    registry.on_id = _title_when_known
    return registry


def _title_when_known(session) -> None:
    """The name an opener gave a conversation goes on the ledger once the
    CLI has given it an id, which is after the ask that named it answered."""
    sid, named = session.session_id, session.named
    if sid and named:
        asyncio.get_running_loop().run_in_executor(
            None, run_sources.record_title, sid, named)


# A person's chat, named by what it is about once it has a first reply
# (#1119). The list showed the first words typed — "You are …", a typo, a
# pasted prompt — because brAIn's chat runs `claude -p`, whose transcripts
# carry no `ai-title`, and `conversations.short_title` can only cut the
# words it is given. One small run reads the opening exchange and names
# it; the name goes on the run-sources ledger as the conversation's
# recorded title, which is what every opener brAIn writes already does, so
# the list reads it with no new path. Only a conversation nobody else named:
# a machine's (claimed by a source), one an opener titled as it opened, and
# one that IS one of brAIn's own openers keep theirs. Once per conversation
# per run of the add-on, whatever the run answers: a failed run leaves the
# first-words title, which is what the list showed before.
CHAT_TITLE_SYSTEM = (
    "You name conversations for a list. Answer with the title only: two to "
    "six words saying what the conversation is about, in the language it is "
    "in, sentence case, no quotes and no full stop. Name the topic, not the "
    "request, and never the assistant.")
CHAT_TITLE_TIMEOUT_S = 90
CHAT_TITLE_CHARS = 1500
CHAT_TITLE_WORDS = 8
_CHAT_TITLED: set[str] = set()


def _title_after_reply(session) -> None:
    sid = str(getattr(session, "session_id", "") or "")
    if not sid or sid in _CHAT_TITLED:
        return
    _CHAT_TITLED.add(sid)
    asked = next((str(e.get("text") or "") for e in session.events
                  if e.get("type") == "user" and e.get("text")), "")
    said = next((str(e.get("text") or "") for e in session.events
                 if e.get("type") == "text" and e.get("text")), "")
    if not asked.strip() or not said.strip():
        return
    try:
        asyncio.get_running_loop().create_task(_title_chat(sid, asked, said))
    except RuntimeError:
        pass   # no loop: nothing to run it on, and the first words stand


def _chat_title_from(text: str) -> str:
    """The title a run answered, or "" for an answer that is not one."""
    line = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    line = re.sub(r"^(?:title\s*:\s*|#+\s*)", "", line, flags=re.I)
    line = line.strip(" \"'\u201c\u201d\u2018\u2019*_`").rstrip(".!:;,")
    words = line.split()
    if not words or len(words) > CHAT_TITLE_WORDS:
        return ""
    return conversations.clip_title(" ".join(words))


async def _title_chat(sid: str, asked: str, said: str) -> None:
    """Name one conversation. Never raises."""
    try:
        if run_sources.lookup([sid]).get(sid) or run_sources.titles([sid]).get(sid):
            return
        if conversations.known_title(asked, "you") is not None:
            return
        prompt = ("The first message of a conversation:\n"
                  + textclip.clip(asked.strip(), CHAT_TITLE_CHARS)
                  + "\n\nThe first reply:\n"
                  + textclip.clip(said.strip(), CHAT_TITLE_CHARS)
                  + "\n\nThe title:")
        result = await _claude(
            engine.run_claude, prompt, CHAT_TITLE_SYSTEM, eff_model(),
            CHAT_TITLE_TIMEOUT_S, 1, "chat_title", job="chat_title")
        title = _chat_title_from(result.get("text") or "")
        if title:
            await asyncio.to_thread(run_sources.record_title, sid, title)
    except Exception as exc:  # noqa: BLE001 — the first words stay the title
        log.info("could not title a chat: %s", exc)


def _chat() -> "chat_session.ChatSession":
    """The attached session — the conversation the view is on.

    There are several of them now (see chat_session.SessionRegistry), and
    every route that acts on "the chat" acts on this one: send, stop, the
    model picker, the handoff, the stream. Switching is what changes which
    session that is, and it stops nothing.
    """
    registry = _chat_registry()
    session = registry.attached()
    # Resolved per call rather than at startup: the model is editable from
    # ⚙ Settings, from the Configuration tab and from the chat's own model
    # picker, and a chat session started before an edit should not keep the
    # old one for as long as it lives. The permission switch is the same:
    # it applies on the next send, through the respawn `send` already does.
    session.model = eff_chat_model()
    session.skip_permissions = registry.skip_permissions
    return session


async def _chat_for(source) -> "chat_session.ChatSession":
    """The conversation THIS viewer named, never another device's.

    Every device used to act on one shared "attached" session, so a phone
    sending into conversation A after a desktop opened B landed its message
    in B. The panel now names its own conversation on every send, stop,
    model pick and approval answer: ``session_key`` (the session object's
    handle, which a fresh chat has before the CLI names it) and/or
    ``session_id``. A named conversation the registry is not holding (a
    restart, a trim) is held again to be read — never attached, so nobody
    else's view moves — and the send that follows starts its process. A
    name that matches nothing is refused rather than quietly answered by
    some other conversation. A caller that names nothing (an older panel,
    the CLI) keeps the old meaning: the attached one.
    """
    registry = _chat_registry()
    key = str(source.get("session_key") or "").strip()
    session_id = str(source.get("session_id") or "").strip()
    session = registry.by_key(key) if key else None
    if session is None and session_id:
        session = registry.get(session_id)
        if session is None:
            if await asyncio.to_thread(chat_session.terminal_holds,
                                       session_id):
                raise web.HTTPConflict(reason=chat_session.TERMINAL_HOLDS)
            if not chat_session.safe_id(session_id):
                raise web.HTTPBadRequest(reason="that is not a conversation id")
            replay = await asyncio.to_thread(
                conversations.transcript, chat_session.WORK_DIR, session_id)
            try:
                session = await registry.hold(session_id, replay)
            except ValueError as exc:
                raise web.HTTPBadRequest(reason=_refusal(exc))
            except RuntimeError as exc:
                raise web.HTTPConflict(reason=_refusal(exc))
    if session is None:
        if key or session_id:
            raise web.HTTPNotFound(
                reason="that conversation is no longer open — start a new "
                       "chat or pick it from the list")
        return _chat()
    session.model = eff_chat_model()
    session.skip_permissions = registry.skip_permissions
    return session


# How long a send waits for its message to reach a process before it
# answers "accepted" and lets the stream report the rest. A process that
# is already up takes milliseconds; a spawn is watched for up to
# START_GRACE per attempt (two or three of them on a resume that falls
# back), which held the request 20-30 s — long enough for a proxy in front
# of ingress to give up on it.
SEND_HOLD_S = 3.0
_SEND_TASKS: set = set()


async def _deliver(session: "chat_session.ChatSession", text: str,
                   pictures: list[str], by: str = "") -> dict:
    """Room for the process, then the message — the whole of a send."""
    await _chat_registry().room_for(session)
    return await session.send(text, pictures, by)


def _send_failed(session, text: str, pictures: list[str],
                 exc: BaseException) -> None:
    """A send that failed after its request had already answered: the
    stream says so, and hands the words and the pictures back so the box
    can refill."""
    reason = _refusal(exc) if isinstance(exc, Exception) else "stopped"
    session._emit({"type": "send_failed", "text": text,
                   "pictures": pictures, "reason": reason},
                  keep=False)
    session._emit({"type": "notice",
                   "text": f"That message was not sent: {reason}"})


async def _send_promptly(session, text: str,
                         pictures: list[str] | None = None,
                         by: str = "") -> dict:
    """Send, answering within ``SEND_HOLD_S`` whatever the spawn does.
    ``by`` is the person who typed it, for a message somebody did.

    The send itself runs as a task. Done in time, its own answer (or its
    own refusal) is the response, exactly as before. Not done in time,
    the response is ``accepted`` with the conversation's names, and the
    task carries on: its user turn, its state and any failure arrive on
    the stream the panel is already reading.
    """
    pictures = pictures or []
    task = asyncio.create_task(_deliver(session, text, pictures, by))
    _SEND_TASKS.add(task)
    task.add_done_callback(_SEND_TASKS.discard)

    def _settled(t: asyncio.Task) -> None:
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            log.warning("chat: a send failed after it was accepted: %s", exc)
            _send_failed(session, text, pictures, exc)

    done, _ = await asyncio.wait({task}, timeout=SEND_HOLD_S)
    if task in done:
        return task.result()
    # Only from here on: a refusal in time is this request's answer, and the
    # stream saying it too put the words back twice.
    task.add_done_callback(_settled)
    return {"ok": True, "accepted": True, "pending": True,
            "session_id": session.session_id, "key": session.key}


async def h_chat_stream(request: web.Request) -> web.StreamResponse:
    """Server-sent events: a snapshot, then everything as it happens.

    The snapshot is the first frame rather than a separate GET so there is
    no window between "what the transcript was" and "what happened next" —
    a reconnect that has to stitch two requests together is a reconnect that
    drops an event eventually.

    It never answers with an error status, past the 403 to a caller that
    may not read conversations (`_conversations_gate`). Opening Ask is the first thing
    that asks for the attached session, which on a fresh install or after
    a close is a conversation nobody has started — and an error there is
    the panel's EventSource retrying into the same answer, logged as a
    failure on every visit, about a state that is simply "nothing yet".
    Whatever goes wrong building the session or its snapshot is answered
    with an empty snapshot carrying the reason, on a 200 stream.
    """
    chat_context_area._conversations_gate(request)

    def empty(exc: Exception) -> dict:
        log.warning("chat stream: no session to show yet: %s", exc)
        return {"type": "snapshot", "session_id": None, "events": [],
                "state": "idle", "error": _refusal(exc)}

    first = None
    # A viewer that names its own conversation (``?session_key=`` and/or
    # ``?session_id=``) is served that one and is not moved by another
    # device's switch; one that names nothing, or names a conversation that
    # is gone, gets the attached one as before.
    named = bool(request.query.get("session_key")
                 or request.query.get("session_id"))
    try:
        try:
            session = await _chat_for(request.query) if named else _chat()
        except web.HTTPException:
            named = False
            session = _chat()
    except Exception as exc:   # noqa: BLE001 — see the docstring
        session, first = None, empty(exc)
    resp = web.StreamResponse(headers={
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache, no-transform",
        # Ingress puts nginx in front of us; without this it buffers the
        # stream and the page sits blank until the turn is over.
        "X-Accel-Buffering": "no",
    })
    try:
        await resp.prepare(request)
    except ConnectionError:
        # Hung up before the first byte; nothing was subscribed yet.
        return resp
    # With no session, a queue nothing feeds: the stream stays open rather
    # than ending into a reconnect loop, and asks again every couple of
    # seconds (below) until there is a session to hand the panel over to.
    queue = session.subscribe() if session is not None else asyncio.Queue()

    async def send(payload: dict) -> None:
        await resp.write(b"data: " + json.dumps(payload).encode() + b"\n\n")

    try:
        if first is None:
            try:
                first = _chat_snapshot(session)
            except Exception as exc:   # noqa: BLE001 — see the docstring
                first = empty(exc)
        await send(first)
        registry = chat_session.registry()
        if session is not None and not named \
                and registry.attached() is not session:
            # Attached somewhere else between picking the session and
            # subscribing to it. The `switched` event that would have said
            # so went to the queue this stream does not hold, so it is
            # re-sent here rather than leaving a viewer watching a
            # conversation nobody is in — a narrow race, and the only one
            # whose failure is permanent.
            await send({"type": "switched",
                        "session_id": registry.attached().session_id or "",
                        "key": registry.attached().key})
        while True:
            try:
                event = await asyncio.wait_for(
                    queue.get(), timeout=20 if session is not None else 2)
            except asyncio.TimeoutError:
                if session is None:
                    # Nothing to subscribe to was the problem; the moment
                    # there is, the panel reconnects to it the way it does
                    # after any switch.
                    try:
                        now = _chat()
                        await send({"type": "switched",
                                    "session_id": now.session_id or "",
                                    "key": now.key})
                        break
                    except Exception:   # noqa: BLE001 — still nothing
                        pass
                # A comment frame: proves the connection to both ends and
                # keeps any intermediary from reaping an idle stream.
                await resp.write(b": ping\n\n")
                continue
            if event.get("event") == "__overflow__":
                # This stream fell behind and the session dropped it. End
                # the response so the EventSource reconnects to a fresh
                # snapshot, rather than idling on a queue nothing feeds.
                break
            if named and event.get("type") == "switched":
                # The shared "attached" pointer moved — another device's
                # doing. A viewer that named its own conversation stays on
                # it; its own switches reconnect it by key.
                continue
            await send(event)
    except (ConnectionError, asyncio.CancelledError):
        # The viewer closed the tab, locked the phone, or the task was
        # cancelled (ConnectionError covers a reset, a broken pipe and
        # aiohttp's "Connection lost"). Nobody is left to send to. Only
        # this stream's queue goes: the session and its transcript are
        # untouched, so a reconnect gets the snapshot.
        log.info("chat stream: viewer disconnected")
    finally:
        if session is not None:
            session.unsubscribe(queue)
    return resp


async def h_chat_send(request: web.Request) -> web.Response:
    chat_context_area._drive_gate(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected an object")
    session = await _chat_for(body)
    if session.session_id and not session.alive() \
            and await asyncio.to_thread(chat_session.terminal_holds,
                                        session.session_id):
        # Held here with no process, and running in the terminal since (a
        # switch, or `/resume` typed there): this message would start a
        # second one beside it.
        raise web.HTTPConflict(reason=chat_session.TERMINAL_HOLDS)
    text = str(body.get("text") or "").strip()
    # The person typing, from the ingress request's own user: their profile
    # rides on this conversation's next context hook (`h_chat_context`).
    speaker = await asyncio.to_thread(chat_context_area._viewer_person, request)
    if speaker:
        session.speaker = speaker
    try:
        pictures = chat_pictures.wanted(body.get("pictures"))
        if not text and not pictures:
            raise ValueError("empty message")
        if len(text) > chat_session.MAX_TEXT_CHARS:
            raise ValueError("message too long")
        # A conversation opened to be read has no process yet; the one this
        # message starts is counted against the cap like any other spawn —
        # and answered within SEND_HOLD_S, whatever the spawn takes.
        out = await _send_promptly(session, text, pictures, speaker or "")
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    except RuntimeError as exc:
        raise web.HTTPConflict(reason=_refusal(exc))
    return web.json_response(
        {**out, "session_id": session.session_id, "key": session.key})


async def h_chat_picture_add(request: web.Request) -> web.Response:
    """POST one picture as the raw body; answers {id}. The message
    that carries it names the id. Read off the stream with its own cap,
    since a picture can be past the app's 1 MB body cap."""
    chat_context_area._drive_gate(request)
    data = bytearray()
    while True:
        chunk = await request.content.read(65536)
        if not chunk:
            break
        data += chunk
        if len(data) > chat_pictures.MAX_BYTES:
            raise web.HTTPBadRequest(text=chat_pictures.TOO_BIG)
    if chat_pictures.media_type(bytes(data)) is None:
        raise web.HTTPBadRequest(text=chat_pictures.NOT_A_PICTURE)
    try:
        picture = await asyncio.to_thread(chat_pictures.save, bytes(data))
    except OSError:
        log.exception("could not keep a chat picture")
        raise web.HTTPInternalServerError(
            text="brAIn could not keep that picture; the add-on log says why.")
    return web.json_response({"id": picture})


async def h_chat_picture(request: web.Request) -> web.Response:
    """One attached picture, to whoever may read the conversations."""
    chat_context_area._conversations_gate(request)
    got = await asyncio.to_thread(chat_pictures.load, request.match_info["id"])
    if got is None:
        raise web.HTTPNotFound(text="that picture is no longer kept")
    data, ctype = got
    return web.Response(body=data, content_type=ctype, headers={
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


async def h_chat_dictate(request: web.Request) -> web.Response:
    """POST raw 16 kHz mono S16LE: the chat's mic (#2242, `dictation.py`).
    Answers {ok, text, error}; the page puts the text in the message box,
    where it can be edited before it is sent. Read off the stream with its
    own cap, because a minute of speech is past the app's 1 MB body cap."""
    chat_context_area._drive_gate(request)
    pcm = bytearray()
    while True:
        chunk = await request.content.read(65536)
        if not chunk:
            break
        pcm += chunk
        if len(pcm) > dictation.MAX_BYTES:
            return web.json_response(
                {"ok": False, "text": "", "error": dictation.TOO_LONG})
    return web.json_response(await dictation.transcribe(bytes(pcm)))


async def h_chat_stop(request: web.Request) -> web.Response:
    chat_context_area._drive_gate(request)
    session = await _chat_for(await _json_body(request))
    return web.json_response(await session.interrupt())


async def h_chat_new(request: web.Request) -> web.Response:
    """Start a conversation. Whatever else is open carries on.

    On a chat nobody has typed into this reuses the session that is there
    rather than spending a slot on a second empty process — see
    ``SessionRegistry.new``.
    """
    chat_context_area._drive_gate(request)
    body = await _json_body(request)
    registry = _chat_registry()
    # The asking viewer's own conversation, so "reuse the empty one" reuses
    # THEIRS and never another device's empty chat.
    current = registry.by_key(str(body.get("session_key") or ""))
    try:
        return web.json_response(await registry.new(current=current))
    except RuntimeError as exc:
        raise web.HTTPConflict(reason=_refusal(exc))


async def h_chat_handoff(request: web.Request) -> web.Response:
    """Stop the chat session and hand it to the classic terminal — the
    viewer's own conversation when it names one."""
    chat_context_area._drive_gate(request)
    session = await _chat_for(await _json_body(request))
    return web.json_response(await session.handoff())


async def h_chat_conversations(request: web.Request) -> web.Response:
    """Every conversation in this project directory, whichever face made it.

    Read straight out of Claude Code's own store, so a session started in
    the terminal is listed here beside one started in the chat — that is
    what "interchangeable" has to mean to be worth saying.

    "Whichever face" turned out to include faces that are not a person.
    Voice, the automation listener and the memory consolidator all drive
    the same CLI from /config, so on a house that uses them the rail filled
    with machine prompts — forty copies of the consolidator's opening line
    with your own chats somewhere underneath. Each row now says whose it
    is, and ``?source=`` picks which to show; the default is yours, because
    the rail is a list of your conversations.
    """
    chat_context_area._conversations_gate(request)
    registry = _chat_registry()
    session = _chat()
    wanted = request.query.get("source", "you")
    if wanted in ("", "all"):
        config_sources: tuple | None = None
        engine_sources: tuple = tuple(sorted(run_sources.ENGINE_SOURCES))
    else:
        picked = [s for s in wanted.split(",")
                  if s == "you" or run_sources.known(s)] or ["you"]
        config_sources = tuple(
            s for s in picked if s not in run_sources.ENGINE_SOURCES)
        engine_sources = tuple(
            s for s in picked if s in run_sources.ENGINE_SOURCES)
    # The open conversation is listed too — the panel marks it as "where
    # you are" rather than offering it. Hiding it made the row you had just
    # opened vanish from the rail, which read as the conversation being
    # lost; a list that silently omits the current item makes you wonder
    # where it went.
    # A page of 30, and more on "Show older" (`?limit=`, #1919): a person
    # who talks to brAIn a few times a day had a month in more than 30 rows,
    # so a conversation from three weeks ago was never on the list at all.
    # One row past the page says whether there is more.
    try:
        limit = int(request.query.get("limit") or CHATS_PAGE)
    except ValueError:
        limit = CHATS_PAGE
    limit = max(1, min(limit, CHATS_MAX))
    rows: list[dict] = []
    if config_sources is None or config_sources:
        rows += await asyncio.to_thread(
            conversations.listing, chat_session.WORK_DIR, limit + 1,
            config_sources)
    if engine_sources:
        # Card and fix runs live in the engine's own project directory (it
        # runs from CLAUDE_HOME), and they are records, not places to go:
        # `view_only` is what tells the panel to open a reader instead of
        # resuming. Unclaimed ids there belong to nobody — see listing().
        rows += [
            {**row, "view_only": True}
            for row in await asyncio.to_thread(
                conversations.listing, engine.CLAUDE_HOME, limit + 1,
                engine_sources, "")
        ]
        rows.sort(key=lambda r: r["modified"], reverse=True)
    more = len(rows) > limit
    rows = rows[:limit]
    # Which of these the panel is holding a process for, joined here and
    # once: the listing is Claude Code's store and the marks are ours, and
    # two surfaces each doing their own join is two chances to disagree
    # about whether a row is answering.
    marks = {row["session_id"]: row for row in registry.live()}
    for row in rows:
        mark = marks.get(row["id"])
        row["live"] = bool(mark and mark["live"])
        row["busy"] = bool(mark and mark["busy"])
        row["needs_ok"] = bool(mark and mark["needs_ok"])
        # The pill and the sentence, from the one function that decides
        # them — a record for an engine-store row, and for the rest the
        # held session or the flag its transcript kept across a restart.
        row["row_state"] = registry.row_state(
            row["id"], view_only=bool(row.get("view_only")))
        _discussion_row(row, registry)
    # brAIn's terminal windows: Claude processes too, listed so they are
    # neither invisible nor opened a second time. A row a window holds is
    # marked, and pressing it brings that window forward instead of a
    # second `--resume`; a window on a conversation it started itself has
    # no row in the store yet, so it is listed on its own.
    windows = await asyncio.to_thread(chat_session.terminal_windows)
    held = {w["session_id"]: w for w in windows if w["session_id"]}
    for row in rows:
        window = held.get(row["id"])
        if window is not None:
            row["terminal"] = {"window_id": window["window_id"]}
    return web.json_response({
        "conversations": rows,
        "more": more,
        "current": session.session_id,
        "sources": await asyncio.to_thread(_conversation_source_counts),
        "sessions": registry.live(),
        "terminal": windows,
        "max_sessions": chat_session.max_sessions(),
    })


# The Chats list's page, and the most "Show older" reaches: what the listing
# reads of a person's rows at most (`conversations.MAX_FILTER_SCAN`, 400).
CHATS_PAGE = 30
CHATS_MAX = 400


async def h_terminal_holds(request: web.Request) -> web.Response:
    """POST {pane, session_id}: the terminal's SessionStart hook says which
    conversation the Claude in its pane now holds (`brain-chat-context.py
    --session-start`), so a /resume or /clear inside the CLI keeps the
    window's tag true and the chat never resumes it beside the terminal
    (#1915). The terminal's Claude holds the key; nothing else may tag."""
    chat_context_area._conversations_gate(request)
    body = await _json_body(request)
    tagged = await asyncio.to_thread(
        chat_session.tag_terminal_pane, str(body.get("pane") or ""),
        str(body.get("session_id") or ""))
    return web.json_response({"ok": bool(tagged)})


async def h_terminal_select(request: web.Request) -> web.Response:
    """POST {window_id}: bring one of brAIn's terminal windows forward."""
    chat_context_area._drive_gate(request)
    body = await _json_body(request)
    window_id = str(body.get("window_id") or "")
    selected = await asyncio.to_thread(
        chat_session.select_terminal_window, window_id)
    if not selected:
        raise web.HTTPNotFound(
            reason="that terminal window is not open any more")
    return web.json_response({"ok": True, "window_id": window_id})


DISCUSS_TITLE_PREFIX = "Discussing: "


def _discussion_row(row: dict, registry) -> None:
    """A discussion is titled by the card it is about, and links back to it.

    A conversation's title is its first message, and a Discuss opener
    starts "Discussing: <the card's title>" (`DISCUSS_PROMPT`) — so every
    discussion in the list used to lead with the same word. The word goes
    and the card's own title stays; ``finding_ts`` is what the panel links
    back to the card with. It is read off the conversation's kept meta,
    never parsed out of the title, so a person who happens to type
    "Discussing:" gets no link to a card that does not exist.
    """
    if row.get("view_only"):
        return
    ts = registry.finding_of(row["id"])
    title = str(row.get("title") or "")
    if ts:
        row["finding_ts"] = ts
        if title.startswith(DISCUSS_TITLE_PREFIX):
            row["title"] = title[len(DISCUSS_TITLE_PREFIX):].strip() or title


def _conversation_source_counts() -> list[dict]:
    """What the filter offers, and how much is behind each choice.

    Only faces that have actually run here are offered: a house with no
    voice assistant should not be given a Voice filter that is empty
    forever, and one that has never had a fix run should not be told the
    concept exists.
    """
    counts = conversations.source_counts(chat_session.WORK_DIR)
    # The engine's directory holds the card and fix runs; its unclaimed
    # rows count toward nobody (the "" default), so an auth self-check
    # never inflates a chip.
    for key, n in conversations.source_counts(
            engine.CLAUDE_HOME, default_source="").items():
        counts[key] = counts.get(key, 0) + n
    # "Chats" leads because it is the default and the odd one out — it is
    # the absence of a claim, not a source. Just "Chats", not "Your chats":
    # under a rail already headed CHATS the possessive answered a question
    # nobody asked, and the blurb carries whose they are. The machine faces
    # follow in alphabetical order, so the row of chips reads as a list
    # rather than as an order somebody would have to already understand.
    out = [{"id": "you", "label": "Chats",
            "blurb": "conversations you started — in this chat "
                     "or the classic terminal",
            "count": counts.get("you", 0)}]
    for key, meta in sorted(run_sources.SOURCES.items(),
                            key=lambda kv: kv[1]["label"].lower()):
        if counts.get(key):
            out.append({"id": key, "label": meta["label"],
                        "blurb": meta["blurb"], "count": counts[key]})
    return out


async def _take_back_from_terminal(session_id: str,
                                   confirmed: bool) -> dict | None:
    """Before the chat takes up a conversation a terminal window still runs
    (the window Continue opened, or the terminal's own first window), that
    Claude is ended first, the way `handoff` stops the chat's before the
    terminal resumes it: taking it up beside the terminal's process forked
    the conversation (#1915). Never without the person's yes, because a
    quiet window can still hold a half-typed message or an approval waiting
    for them, and tmux cannot tell. Returns the question to put when not
    ``confirmed`` (None when nothing holds it); 409 while it is answering."""
    window = await asyncio.to_thread(chat_session.terminal_holds, session_id)
    if window is None:
        return None
    if not confirmed:
        return {"ok": False, "in_terminal": True, "take_back": True,
                "session_id": session_id, "window_id": window["window_id"],
                "message": chat_session.TERMINAL_TAKE_BACK}
    if not await asyncio.to_thread(chat_session.release_terminal_window,
                                   window):
        raise web.HTTPConflict(reason=chat_session.TERMINAL_BUSY)
    return None


async def h_chat_adopt(request: web.Request) -> web.Response:
    """Take up whatever the classic terminal was last doing.

    The other half of the handoff, and the reason the switch is a switch
    rather than two separate rooms. Going the other way is easy — we own the
    chat's process, so we can stop it and tell the terminal which id to
    resume. Coming back, there is nothing to ask: the tmux Claude is not
    ours, it has no API, and it will not tell us what it is in the middle of.

    What it does leave behind is the handoff record and its transcript,
    which Claude Code writes as it goes, and `chat_session.pick_adopted`
    reads both: the conversation the chat handed over, or the one the
    terminal has written to since — never a conversation a chat session
    in the registry is already holding. "The most recently written" was the
    whole rule once, and a background chat that was still answering IS the
    most recently written, so switching back resumed that chat a second
    time beside the session holding it. The consolidator, voice and the
    automation listener write here too, which is why only a person's own
    conversations are candidates at all.

    It goes through the REGISTRY (`open`), so the cap is applied and a
    conversation already held is attached rather than spawned twice, and
    nothing is stopped to make the switch: a chat mid-answer goes on
    answering in the background, which is why this no longer refuses one.
    The terminal's Claude is ended only when it holds the very conversation
    being taken up, after the person said yes (`take_back`;
    `_take_back_from_terminal`, #1915), and its window stays.
    """
    chat_context_area._drive_gate(request)
    take_back = (await _json_body(request)).get("take_back") is True
    registry = _chat_registry()
    attached = _chat()
    held_elsewhere = {s.session_id for s in registry.sessions()
                      if s.session_id and s is not attached}
    recent = await asyncio.to_thread(
        conversations.listing, chat_session.WORK_DIR, 10, ("you",))
    handoff = await asyncio.to_thread(chat_session.read_handoff)
    chosen = chat_session.pick_adopted(recent, handoff, held_elsewhere)
    if (chosen is not None and chosen["id"] == attached.session_id
            and handoff.get("session_id") == chosen["id"]
            and float(chosen.get("modified") or 0) > float(handoff.get("ts") or 0)
            and not attached.alive() and attached.state != "busy"):
        # The ordinary round trip: the chat handed this conversation to the
        # terminal (stopping its own process, so it is still the one on
        # screen) and the terminal carried it on. The id matches, which
        # read as "nothing to take up" — and the pane went on showing the
        # scrollback from before the handoff, with the terminal's turns
        # missing. Nothing is running here to lose, so re-read it.
        ask = await _take_back_from_terminal(chosen["id"], take_back)
        if ask is not None:
            return web.json_response(ask)
        replay = await asyncio.to_thread(
            conversations.transcript, chat_session.WORK_DIR, chosen["id"])
        try:
            out = await attached.resume(chosen["id"], replay)
        except ValueError as exc:
            raise web.HTTPBadRequest(reason=_refusal(exc))
        except RuntimeError as exc:
            raise web.HTTPConflict(reason=_refusal(exc))
        return web.json_response({"ok": True, "adopted": True,
                                  "session_id": out.get("session_id") or chosen["id"],
                                  "title": chosen["title"]})
    if chosen is None or chosen["id"] == attached.session_id:
        # Already the same conversation (or there is nothing to take up):
        # switching is then just a change of renderer, which is the point.
        # Unless the terminal still runs it with nothing new said there: a
        # message here would start a second process, so the same question.
        if attached.session_id and not attached.alive():
            ask = await _take_back_from_terminal(attached.session_id, take_back)
            if ask is not None:
                return web.json_response(ask)
        return web.json_response({"ok": True, "adopted": False,
                                  "session_id": attached.session_id})
    ask = await _take_back_from_terminal(chosen["id"], take_back)
    if ask is not None:
        return web.json_response(ask)
    replay = []
    if registry.get(chosen["id"]) is None:
        replay = await asyncio.to_thread(
            conversations.transcript, chat_session.WORK_DIR, chosen["id"])
    try:
        out = await registry.open(chosen["id"], replay)
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    except RuntimeError as exc:
        # The cap, and only the cap: every live chat is busy and there is
        # no idle one to pause. Its own sentence says so.
        raise web.HTTPConflict(reason=_refusal(exc))
    return web.json_response({"ok": True, "adopted": True,
                              "session_id": out.get("session_id") or chosen["id"],
                              "title": chosen["title"]})


async def h_chat_model(request: web.Request) -> web.Response:
    """Pick the chat's model, from the chat.

    Stores the choice as the panel's ``chat_model`` (empty = follow the
    global model option) and applies it to the live session, which means a
    restart — the model is an argv flag — with ``--resume`` carrying the
    conversation across, the same way stopping an old CLI already does.
    """
    chat_context_area._drive_gate(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected an object")
    session = await _chat_for(body)
    if session.state == "busy":
        # Refused before anything is saved: a choice that half-applies —
        # stored but not running — reads as a picker that lies. The one
        # refusal switching conversations did not take away, and it says
        # which conversation it is about now that there can be several.
        raise web.HTTPConflict(
            reason="this conversation is still being answered — stop it, or "
                   "switch to another chat and pick the model there")
    try:
        settings = settings_store.save({"chat_model": body.get("model")})
    except ValueError:
        # The one thing save() can reject here, said in fixed words rather
        # than echoing exception text into a response (CodeQL reads that as
        # information exposure, and the message is knowable anyway).
        raise web.HTTPBadRequest(text="chat_model must be a string or null")
    try:
        out = await session.set_model(eff_chat_model())
    except RuntimeError as exc:
        # Only raised when a turn started between the busy check above and
        # here — the session's own sentence, which says the same thing.
        raise web.HTTPConflict(reason=_refusal(exc))
    out["chat_model"] = settings.get("chat_model") or ""
    # The terminal is the same Claude Code: its next session starts on the
    # model just picked.
    await asyncio.to_thread(voice_area._write_terminal_prompt)
    return web.json_response(out)


async def h_chat_permission(request: web.Request) -> web.Response:
    """Answer the approval the turn is waiting on.

    The chat's version of the TUI's permission prompt: the CLI asked over
    its control channel, the panel drew a card, and this is the card's
    button. The id must match the pending request — an answer to a question
    that has been withdrawn, timed out or already answered is refused
    rather than guessed about.
    """
    chat_context_area._drive_gate(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected an object")
    # A question card's answers ride along: question text → answer string,
    # exactly what respond_permission folds into updatedInput. Anything
    # that is not a flat object of strings is refused here, before it can
    # become a schema failure inside the CLI.
    answers = body.get("answers")
    if answers is not None:
        if not isinstance(answers, dict) or not all(
                isinstance(k, str) and isinstance(v, str)
                for k, v in answers.items()):
            raise web.HTTPBadRequest(
                text="answers must map question text to an answer string")
    session = await _chat_for(body)
    try:
        return web.json_response(await session.respond_permission(
            str(body.get("id") or ""), bool(body.get("allow")),
            answers=answers,
            # "Always allow this": the card's own suggestion, handed back as
            # the CLI's updatedPermissions. Only ever what the CLI offered —
            # the request carries a yes, never a rule.
            always=body.get("always") is True))
    except ValueError as exc:
        # Fixed words, not the exception's text — CodeQL reads echoed
        # exception text as information exposure, and these messages are
        # knowable anyway.
        if "answer the questions" in str(exc):
            raise web.HTTPBadRequest(text="answer the questions first")
        if "always allow" in str(exc):
            raise web.HTTPBadRequest(
                text="there is nothing to always allow on this request")
        raise web.HTTPNotFound(text="that request is no longer waiting")
    except RuntimeError as exc:
        raise web.HTTPConflict(reason=_refusal(exc))


async def h_chat_conversation_delete(request: web.Request) -> web.Response:
    """Delete one conversation from the list — with an Undo, not a shrug.

    The file is moved into a trash directory rather than unlinked, so the
    toast's Undo can put back exactly what was taken. A conversation that
    something is holding open is refused — not only the attached one:
    deleting the ground a live session stands on either kills it or quietly
    forks it, and now that several may be live at once "the one on screen"
    is no longer the same question as "the ones in use". The refusal names
    the close route, because a refusal with no way to satisfy it is a dead
    end.
    """
    chat_context_area._drive_gate(request)
    registry = _chat_registry()
    session_id = request.match_info["id"]
    if registry.get(session_id) is not None:
        raise web.HTTPConflict(
            reason="that conversation still has a live session — close it first")
    entry = await asyncio.to_thread(
        conversations.delete, chat_session.WORK_DIR, session_id)
    if entry is None:
        raise web.HTTPNotFound(text="no such conversation")
    return web.json_response({
        "deleted": session_id,
        "undo": undo_store.record("conversation", **entry),
    })


async def h_chat_conversations_delete(request: web.Request) -> web.Response:
    """Delete several conversations in one press — one Undo for the lot.

    The single-delete's rules apply per row: each file moves to the trash,
    and a conversation with a live session is skipped rather than failing
    the batch — a select-all that refuses outright because one open chat
    was in it teaches people to deselect one row by trial and error. What
    was skipped is reported, so the toast can say it.
    """
    chat_context_area._drive_gate(request)
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("ids"), list):
        raise web.HTTPBadRequest(text="expected {ids: [...]}")
    ids = [str(i) for i in body["ids"] if isinstance(i, str) and i]
    if not ids:
        raise web.HTTPBadRequest(text="nothing selected")
    if len(ids) > conversations.TRASH_MAX:
        # The trash is the undo, and it caps at TRASH_MAX: accepting more
        # than fits would silently make the oldest of THIS batch
        # unrestorable while the toast still offers to restore it.
        raise web.HTTPBadRequest(
            text=f"at most {conversations.TRASH_MAX} at a time")
    registry = _chat_registry()
    deleted, entries, skipped = [], [], []
    for session_id in dict.fromkeys(ids):     # de-duped, order kept
        if registry.get(session_id) is not None:
            skipped.append(session_id)
            continue
        entry = await asyncio.to_thread(
            conversations.delete, chat_session.WORK_DIR, session_id)
        if entry is None:
            skipped.append(session_id)
            continue
        deleted.append(session_id)
        entries.append(entry)
    payload: dict = {"deleted": deleted, "skipped": skipped}
    if entries:
        payload["undo"] = undo_store.record("conversations", entries=entries)
    return web.json_response(payload)


async def h_chat_conversation_view(request: web.Request) -> web.Response:
    """One card or fix run, replayed to be read — never resumed.

    These transcripts live in the engine's project directory (insight and
    fix runs execute from CLAUDE_HOME), and they are records: their turns
    ran under the analyst's read-only scoping or the fixer's, with the card
    contract as their brief, and continuing that under the chat's
    permissions would change the conversation's rules mid-thread. So the
    panel opens a reader instead — the same replay pipeline the resume path
    uses, minus the process.
    """
    chat_context_area._conversations_gate(request)
    session_id = request.match_info["id"]
    events = await asyncio.to_thread(
        conversations.transcript, engine.CLAUDE_HOME, session_id)
    if not events:
        raise web.HTTPNotFound(text="no such run")
    return web.json_response({"id": session_id, "events": events})


async def h_chat_resume(request: web.Request) -> web.Response:
    """Open a conversation: attach to it if it is live, resume it if not.

    The route name and the body's shape are unchanged, and so is what
    ``resumed: false`` means — Claude Code no longer holds this
    conversation and a fresh session opened instead. What changed is that
    this no longer stops anything: a conversation left mid-answer goes on
    answering in its own session, and the only 409 left here is the cap
    (every live chat busy, nothing idle to evict), which says so in those
    words rather than blaming the answer you can still see.
    """
    chat_context_area._conversations_gate(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected an object")
    session_id = str(body.get("session_id") or "")
    registry = _chat_registry()
    replay = []
    if registry.get(session_id) is None:
        # Only for a conversation we are not already holding: reading a
        # transcript off disk to replay over a session that has the live
        # one in memory is a slower way to show the same thing, minus the
        # notices that explain how it got here.
        replay = await asyncio.to_thread(
            conversations.transcript, chat_session.WORK_DIR, session_id)
    # `spawn: false` is the rail's: a conversation opened to be read gets
    # its transcript and no process, and the first message starts one.
    # Anything that does not say so keeps the old meaning — "Resume now"
    # and every older caller want the process up straight away.
    spawn = body.get("spawn") is not False
    held = registry.get(session_id)
    if held is None or not held.alive():
        window = await asyncio.to_thread(chat_session.terminal_holds,
                                         session_id)
        if window is not None:
            # A terminal window is running this conversation. A second
            # process on it would fork it, so the answer is where it is —
            # the panel switches to the terminal and brings it forward.
            return web.json_response({
                "ok": False, "in_terminal": True, "session_id": session_id,
                "window_id": window["window_id"],
                "message": chat_session.TERMINAL_HOLDS})
    try:
        out = await registry.open(session_id, replay, spawn=spawn)
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=str(exc))
    except RuntimeError as exc:
        raise web.HTTPConflict(reason=_refusal(exc))
    # What the composer says now that this is the attached conversation:
    # `resumed: false` used to be a toast that vanished, and the row it was
    # about went on looking like any other. The state is the same
    # derivation every row gets, so the composer and the rail agree.
    out["row_state"] = registry.composer_state()
    return web.json_response(out)


async def h_chat_session_close(request: web.Request) -> web.Response:
    """Stop one conversation's process, keeping the conversation.

    The only thing this takes away is a live session; Claude Code still
    holds the conversation and the rail still lists it. It exists because
    deleting a conversation is refused while something is holding it open,
    and a refusal with no way to satisfy it is a dead end.
    """
    chat_context_area._drive_gate(request)
    closed = await _chat_registry().close(request.match_info["id"])
    return web.json_response({"ok": True, "closed": closed})


def _chat_snapshot(session: "chat_session.ChatSession") -> dict:
    """The session's own snapshot, plus what the composer needs to offer.

    The `brain`/`ha` command list rides along here rather than on its own
    endpoint because it is wanted at exactly the moment the snapshot is —
    when the chat opens — and it is cached, so it costs nothing to include.
    So does what the model picker needs: the same static choices ⚙ offers,
    the stored chat override, and the global model it defers to — asking
    /api/settings for those would drag a Supervisor round-trip into opening
    a popover. The global model rides down named as well as identified,
    because the picker's Default row prints the name and the parser that
    produces one lives here.
    """
    settings = settings_store.load()
    default = eff_model()
    return {**session.snapshot(), "cli": cli_commands.listing(),
            "models": engine.MODEL_CHOICES,
            "chat_model": settings.get("chat_model") or "",
            "default_model": default,
            "default_model_label": chat_session.pretty_model(default),
            # Which conversations are live, so the rail's marks are right
            # on the first paint rather than on the first thing that
            # happens to move.
            "sessions": chat_session.registry().live(),
            "max_sessions": chat_session.max_sessions(),
            # What sending into THIS conversation will do, for the line
            # above the message box — derived by the same function the
            # rows use, so the composer never disagrees with the rail.
            "composer_state": chat_session.registry().state_of(session)}


async def h_chat_state(request: web.Request) -> web.Response:
    """The snapshot on its own, for a client whose stream is not up yet.

    ``?session_key=`` / ``?session_id=`` name the viewer's own conversation,
    as the stream's do."""
    chat_context_area._conversations_gate(request)
    return web.json_response(_chat_snapshot(await _chat_for(request.query)))


def routes(app: web.Application) -> None:
    app.router.add_get("/api/chat/stream", h_chat_stream)
    app.router.add_get("/api/chat/state", h_chat_state)
    app.router.add_post("/api/chat/send", h_chat_send)
    app.router.add_post("/api/chat/stop", h_chat_stop)
    app.router.add_post("/api/chat/dictate", h_chat_dictate)
    app.router.add_post("/api/chat/picture", h_chat_picture_add)
    app.router.add_get("/api/chat/picture/{id}", h_chat_picture)
    app.router.add_post("/api/chat/new", h_chat_new)
    app.router.add_post("/api/chat/handoff", h_chat_handoff)
    app.router.add_post("/api/terminal/select", h_terminal_select)
    app.router.add_get("/api/chat/conversations", h_chat_conversations)
    app.router.add_post("/api/chat/adopt", h_chat_adopt)
    app.router.add_post("/api/terminal/holds", h_terminal_holds)
    app.router.add_post("/api/chat/resume", h_chat_resume)
    app.router.add_post("/api/chat/model", h_chat_model)
    app.router.add_post("/api/chat/permission", h_chat_permission)
    app.router.add_post("/api/chat/conversations/delete",
                        h_chat_conversations_delete)
    app.router.add_post("/api/chat/conversation/{id}/delete",
                        h_chat_conversation_delete)
    app.router.add_get("/api/chat/conversation/{id}/view",
                       h_chat_conversation_view)
    app.router.add_post("/api/chat/session/{id}/close", h_chat_session_close)
