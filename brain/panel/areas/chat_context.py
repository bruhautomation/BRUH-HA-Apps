"""What the chat knows before you type: instructions, past chats, people, imports."""
from __future__ import annotations

import asyncio
import collections
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

from aiohttp import web

import brief
import chat_session
import context_map
import conversation_digest
import dispatch
import engine
import facts_store
import findings_store
import hypotheses
import instructions
import knowledge_store
import ownership
import people
import personality
import presence
import resident
import sre
import undo_store
import unfix
import weekly
from categories import ANALYST_SYSTEM, HOUSE_CHARS, SYSTEM_PROMPT

import areas.card_runs as card_runs_area
import areas.chat as chat_area
import areas.knowledge as knowledge_area
import areas.presence_loop as presence_loop_area
import areas.voice as voice_area
from areas.options import SHARED_MEMORY_FILE, eff_gather_mode, yolo_mode
from areas.common import (
    _ENTITY_IN_TEXT_RE, _FACTS_CTX, _NAMES, _json_body, _read_shared_memory,
    _refusal, _submit_memory, person_only,
)

log = logging.getLogger("brain")


async def h_instructions(request: web.Request) -> web.Response:
    """Every instruction brAIn gives Claude (instructions.CATALOG) and the
    files Claude reads, for ⚙ › Instructions."""
    await asyncio.to_thread(instructions.sync)
    return web.json_response({"items": await asyncio.to_thread(instructions.listing),
                              "dir": str(instructions.DIR)})


def _instruction_key(request: web.Request) -> str:
    key = request.match_info.get("key", "")
    if key not in instructions.CATALOG and key not in instructions.FILES:
        raise web.HTTPNotFound(text="no such instruction")
    return key


async def h_instruction_get(request: web.Request) -> web.Response:
    key = _instruction_key(request)
    return web.json_response(await asyncio.to_thread(instructions.detail, key))


async def h_instruction_put(request: web.Request) -> web.Response:
    key = _instruction_key(request)
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="send {text}")
    text = (body or {}).get("text") if isinstance(body, dict) else None
    if not isinstance(text, str):
        raise web.HTTPBadRequest(text="send {text}")
    # A refusal is a sentence the module composes, asked before anything is
    # written; an error past that point is logged, not sent to the browser.
    prompt = key in instructions.CATALOG
    problem = await asyncio.to_thread(
        instructions.check if prompt else instructions.file_refusal, key, text)
    if problem:
        raise web.HTTPConflict(text=problem)
    try:
        if prompt:
            await asyncio.to_thread(instructions.save, key, text)
            if key == "chat_identity":
                await asyncio.to_thread(voice_area._write_terminal_prompt)
        else:
            await asyncio.to_thread(instructions.write_file, key, text)
    except (ValueError, OSError):
        log.exception("could not save an instruction")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    return web.json_response(await asyncio.to_thread(instructions.detail, key))


async def h_instruction_reset(request: web.Request) -> web.Response:
    key = _instruction_key(request)
    if key not in instructions.CATALOG:
        raise web.HTTPConflict(text="only a prompt has a shipped text to go back to")
    await asyncio.to_thread(instructions.reset, key)
    if key == "chat_identity":
        await asyncio.to_thread(voice_area._write_terminal_prompt)
    return web.json_response(await asyncio.to_thread(instructions.detail, key))


async def h_instruction_seen(request: web.Request) -> web.Response:
    """I've seen it: the household read what changed in brAIn's own text and
    keeps their version, which is compared with today's text from now on."""
    key = _instruction_key(request)
    if key not in instructions.CATALOG:
        raise web.HTTPConflict(text="only a prompt has a shipped text to compare with")
    await asyncio.to_thread(instructions.seen, key)
    return web.json_response(await asyncio.to_thread(instructions.detail, key))


async def h_terminal_open(request: web.Request) -> web.Response:
    """POST {session_id?, prompt?}: open the terminal on a conversation, or
    on a new one that starts with these words."""
    _drive_gate(request)
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        body = {}
    if not isinstance(body, dict):
        body = {}
    session_id = str(body.get("session_id") or "").strip()
    prompt = str(body.get("prompt") or "").strip()
    return web.json_response(await voice_area._open_terminal(session_id, prompt))

# What the context hook may hand one message, and how hard it looks.
CHAT_CONTEXT_CHARS = 1500
CHAT_CONTEXT_ENTITIES = 12
CHAT_CONTEXT_PROMPT_CHARS = 4000
# A friendly name shorter than this is a word that turns up in sentences
# about anything ("tv", "fan") and is not evidence the message is about it.
CHAT_CONTEXT_MIN_NAME = 4


def _subjects_in(text: str) -> tuple[list[str], list[str]]:
    """The entities and areas a message names, off the last checks pass.

    People type "the kitchen light", not `light.kitchen`, so an id written
    out counts and so does a friendly name appearing as whole words. Both
    come off `_NAMES`/`_FACTS_CTX` — the snapshot the pass already read —
    and an entity nothing has seen is not guessed at. Deterministic and
    bounded: this runs synchronously ahead of every chat message.
    """
    low = " ".join(str(text or "").lower().split())
    entities: list[str] = []

    def take(eid: str) -> None:
        if eid not in entities and len(entities) < CHAT_CONTEXT_ENTITIES:
            entities.append(eid)

    for m in _ENTITY_IN_TEXT_RE.finditer(low):
        if m.group(0) in _NAMES:
            take(m.group(0))
    for eid, row in list(_NAMES.items()):
        if len(entities) >= CHAT_CONTEXT_ENTITIES:
            break
        name = str((row or {}).get("name") or "").strip().lower()
        if len(name) < CHAT_CONTEXT_MIN_NAME or name not in low:
            continue
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", low):
            take(eid)
    areas = []
    for area_id, name in (_FACTS_CTX.get("areas") or {}).items():
        label = str(name or "").strip().lower()
        if len(label) >= 3 and label in low and re.search(
                r"(?<!\w)" + re.escape(label) + r"(?!\w)", low):
            areas.append(area_id)
    return entities, areas


# Which fact lines each conversation has already been handed, so a fact
# rides into it once. The hook's context is added to the turn and stays in
# the conversation, and `retrieval_block` leads with the house's core facts
# every time — without this, a forty-message chat carries the same standing
# preferences forty times, paid for on every turn after. In memory and
# bounded: a restart hands each conversation its facts once more, which is
# one repeat rather than one per message.
CHAT_CONTEXT_SESSIONS = 32
CHAT_CONTEXT_LINES_KEPT = 400
_CHAT_CONTEXT_GIVEN: "collections.OrderedDict[str, set]" = collections.OrderedDict()


def _not_yet_given(session_id: str, block: str) -> str:
    """``block`` less the fact lines this conversation already has.

    Keyed on the CLI's own session id, which the hook is handed on stdin;
    a message with none (an older CLI) is told everything, which is what
    the hook did before it could tell."""
    sid = str(session_id or "")[:128]
    if not sid or not block:
        return block
    given = _CHAT_CONTEXT_GIVEN.pop(sid, set())
    _CHAT_CONTEXT_GIVEN[sid] = given
    while len(_CHAT_CONTEXT_GIVEN) > CHAT_CONTEXT_SESSIONS:
        _CHAT_CONTEXT_GIVEN.popitem(last=False)
    fresh = [line for line in block.splitlines()
             if line.startswith("- ") and line not in given]
    if len(given) < CHAT_CONTEXT_LINES_KEPT:
        given.update(fresh[:CHAT_CONTEXT_LINES_KEPT - len(given)])
    return (facts_store.MEMORY_HEAD + "\n" + "\n".join(fresh)) if fresh else ""


def _chat_context(prompt: str, session_id: str = "") -> str:
    """What brAIn remembers that bears on one message, or "".

    The facts store's own retrieval (`facts_store.retrieval_block`) over
    the subjects the message names, plus a lexical recall when it names
    none — the same reader every scheduled run is handed, so the chat is
    told what the brief and the cards are told rather than a third copy of
    "what is relevant". Empty is an answer: the hook then adds nothing.
    A line this conversation was already handed is not handed again.
    """
    text = str(prompt or "")[:CHAT_CONTEXT_PROMPT_CHARS]
    if not text.strip():
        return ""
    entities, areas = _subjects_in(text)
    try:
        block = facts_store.retrieval_block(
            entities=entities, areas=areas, query=text,
            limit_chars=CHAT_CONTEXT_CHARS)
    except Exception as exc:  # noqa: BLE001 — a store that will not read
        log.debug("chat context retrieval failed: %s", exc)
        block = ""
    if not entities and not areas:
        try:
            extra = [r for r in facts_store.recall(query=text, limit=6, used=True)
                     if r.get("text") and r["text"] not in block]
        except Exception:  # noqa: BLE001
            extra = []
        if extra:
            more = "\n".join(f"- {r['text']}" for r in extra)
            block = (block + "\n" + more) if block else (
                facts_store.MEMORY_HEAD + "\n" + more)
    if not block.strip():
        return ""
    if len(block) > CHAT_CONTEXT_CHARS:
        block = block[:CHAT_CONTEXT_CHARS].rsplit("\n", 1)[0]
    block = _not_yet_given(session_id, block)
    if not block.strip():
        return ""
    return ("What brAIn remembers that bears on this message — from its own "
            "facts store, so check anything that matters against the house "
            "before you rely on it:\n" + block)


# How long a conversation can still be told that brAIn took back a change it
# made, and which it has been told: in memory, as the facts are.
TAKEN_BACK_S = 7 * 86400
_TAKEN_BACK_GIVEN: "collections.OrderedDict[str, float]" = collections.OrderedDict()


def _taken_back_from(session_id: str) -> str:
    """The changes this conversation made that brAIn has since undone by
    itself, each said once, or "". A page file is judged when the page next
    loads it, which is after the turn that wrote it has ended."""
    if not session_id:
        return ""
    since = max(time.time() - TAKEN_BACK_S, _TAKEN_BACK_GIVEN.get(session_id, 0))
    rows = [r for r in unfix.taken_back(since)
            if r.get("session") == session_id and float(r["at"]) > since]
    if not rows:
        return ""
    _TAKEN_BACK_GIVEN[session_id] = float(rows[-1]["at"])
    while len(_TAKEN_BACK_GIVEN) > CHAT_CONTEXT_SESSIONS:
        _TAKEN_BACK_GIVEN.popitem(last=False)
    return "\n".join(
        ["brAIn has since taken back a change made in this conversation, so "
         "the file is as it was before. Say so if it was asked for:"]
        + [f"- {r.get('path')}: {r.get('why')}" for r in rows[-3:]])


def _reads_conversations(request: web.Request) -> bool:
    """May this request read the household's conversations? The panel page
    may (it comes through ingress, `ownership.from_ingress`), and so may a
    process holding the conversations key (`chat_session.conversations_key`:
    the person's own chat and terminal, their MCP server and context hook,
    and the voice pool for the LLM API's administrator-checked tool). Not
    a run that only reached loopback, or this container's own address."""
    if ownership.from_ingress(request):
        return True
    given = request.headers.get(chat_session.CONVERSATIONS_KEY_HEADER, "")
    return bool(given) and secrets.compare_digest(
        given.encode(), chat_session.conversations_key().encode())


CONVERSATIONS_READ_REFUSED = ("past conversations are read only from the "
                              "brAIn panel, or by the person's own chat and "
                              "terminal")
# The routes that DRIVE a person's conversation (#1932): send into it, stop,
# start or hand one off, change its model, answer its approval card, close
# or delete one, ask in a new one, or type into the terminal. The page's and
# nobody else's: the key opens reading, and a chat or a terminal that holds it
# is what an approval card is about.
CONVERSATIONS_DRIVE_REFUSED = ("a conversation is driven only from the brAIn "
                               "panel")


def _conversations_gate(request: web.Request,
                        refused: str = CONVERSATIONS_READ_REFUSED) -> None:
    """Refuse a route that returns what was said (#1931) to anything
    `_reads_conversations` does not let in."""
    if not _reads_conversations(request):
        raise web.HTTPForbidden(text=refused)


def _drive_gate(request: web.Request) -> None:
    """`person_only` for a route that drives a conversation."""
    person_only(request, CONVERSATIONS_DRIVE_REFUSED)


async def h_chat_context(request: web.Request) -> web.Response:
    """The chat's `UserPromptSubmit` hook asks here, once per message.

    One implementation of retrieval, on the side that has the registry the
    last checks pass saw (`scripts/brain-chat-context.py` is a few lines of
    plumbing). Answers ``{"context": ""}`` rather than an error for
    anything it cannot use, because the hook turns any failure into
    nothing and a message must never wait on this.
    """
    body = await _json_body(request)
    session_id = str(body.get("session_id") or "")
    # What the household said lately in the chat and the terminal, read
    # beside the facts rather than after them: the hook waits two seconds
    # in all, and a cold read of a long transcript must not cost the facts.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + CHAT_RECENT_WAIT_S
    # Only for a conversation that carries the grant (the panel's chat for
    # the person at it, the terminal), the same one `search_conversations`
    # asks for; the hook reports it from the CLI's environment.
    theirs = _reads_conversations(request)
    granted = body.get("conversations") is True and theirs
    recent = asyncio.create_task(asyncio.to_thread(
        _recent_conversations, session_id if granted else ""))
    text = await asyncio.to_thread(_chat_context, str(body.get("prompt") or ""),
                                   session_id)
    # Who this conversation is with, when the panel's send knew: their
    # profile, once per conversation, ahead of the facts, and only to that
    # conversation itself (its hook holds the conversations key).
    held = chat_area._chat_registry().get(session_id) if session_id else None
    speaker = str(getattr(held, "speaker", "") or "")
    profile = await asyncio.to_thread(
        _profile_for, session_id, speaker) if theirs else ""
    undone = await asyncio.to_thread(_taken_back_from, session_id)
    text = "\n\n".join(part for part in (undone, profile, text) if part)
    # The digests wait only for what is left of their own budget, counted
    # from when this request came in: facts that took that long already
    # are answered at once, never held for the digests.
    left = deadline - loop.time()
    digests = None
    if recent.done():
        digests = recent.result()
    elif left > 0:
        try:
            digests = await asyncio.wait_for(asyncio.shield(recent), left)
        except asyncio.TimeoutError:
            pass
    # A read not finished in time still runs to the end in its thread, so
    # the digests are cached for the next message, which is handed them.
    room = CHAT_CONTEXT_TOTAL - len(text) - 2
    said = conversation_digest.block(digests or [], max_chars=min(
        conversation_digest.BLOCK_MAX_CHARS, room)) if room > 0 else ""
    if session_id and (said or digests == []):
        # Said, or nothing to say: once per conversation either way.
        _RECENT_GIVEN[session_id] = True
        while len(_RECENT_GIVEN) > CHAT_CONTEXT_SESSIONS:
            _RECENT_GIVEN.popitem(last=False)
    if said:
        text = (text + "\n\n" if text else "") + said
    return web.json_response({"context": text})


# What the hook passes on at most (`brain-chat-context.py`'s MAX_CONTEXT):
# the recent conversations take only the room the profile and the facts
# leave, so the hook never cuts them mid-line.
CHAT_CONTEXT_TOTAL = 4000
# How long after a message's context was asked for it still waits on
# reading the recent conversations (from the request, not from the facts).
CHAT_RECENT_WAIT_S = 1.0
# Conversations already handed the recent digests, so they are said once.
_RECENT_GIVEN: "collections.OrderedDict[str, bool]" = collections.OrderedDict()


def _recent_conversations(session_id: str) -> list[dict]:
    """Digests of the person's other conversations from the last day and a
    half, for a conversation not yet handed them (`conversation_digest`).
    Built in code from the transcripts: no model run, a person's
    conversations only. [] for anything else; never raises."""
    if not session_id or session_id in _RECENT_GIVEN:
        return []
    try:
        return conversation_digest.recent(chat_session.WORK_DIR,
                                          exclude=session_id)
    except Exception as exc:  # noqa: BLE001 — continuity is a nicety
        log.debug("could not read the recent conversations: %s", exc)
        return []


async def h_conversations_search(request: web.Request) -> web.Response:
    """A person's past conversations by their words, for the MCP tool
    `search_conversations` and the LLM API's `brain_conversations` (whose
    callers decide who may ask). Only what a person had or asked by voice,
    never a background run's or a scheduled prompt, and only what was said,
    never tool traffic."""
    _conversations_gate(request)
    query = str(request.query.get("q") or "")[:200]
    try:
        limit = max(1, min(20, int(request.query.get("limit") or 8)))
        days = max(0.0, min(400.0, float(request.query.get("days") or 0)))
    except ValueError:
        raise web.HTTPBadRequest(text="limit and days are numbers") from None
    where = str(request.query.get("where") or "")
    if where not in ("", "terminal", "chat", "voice", "desktop", "here"):
        where = ""
    return web.json_response(await asyncio.to_thread(
        conversation_digest.search, chat_session.WORK_DIR, query, limit, days,
        None, where))


# The integration's on/off for its `/api/brain/mcp` (switch.py: "Claude
# connector" on the brAIn System device).
CONNECTOR_SWITCH = "switch.brain_system_claude_connector"


async def h_claude_connector(request: web.Request) -> web.Response:
    """⚙ › Sources: the address Claude desktop and claude.ai add as a custom
    connector to reach brAIn's memory (#1917), and whether Home Assistant's
    Model Context Protocol Server, which serves it, is set up. ⚙ › Features
    reads it too, for brAIn's own connector: its address and its switch.

    The connector is Home Assistant's own `/api/mcp` behind Home Assistant's
    own sign-in, on Home Assistant's address from outside — never this
    add-on's port or its ingress path, which nothing outside can reach.
    Claude's connectors are called from Anthropic's side, so an address
    only the home network knows cannot work, and the panel says so rather
    than offering one. Read only; each part is null when it cannot be read.
    """
    import aiohttp  # noqa: PLC0415 — the client half, deferred like ha_data
    import ha_data  # noqa: PLC0415

    external = remote = None
    set_up = None
    switch = None
    try:
        async with aiohttp.ClientSession() as session:
            try:
                config = await ha_data._rest_get(session, "/config")
                external = str((config or {}).get("external_url") or "") or None
            except Exception as exc:  # noqa: BLE001 — one part of three
                log.debug("connector: no core config: %s", exc)
            try:
                # brAIn's own connector (`custom_components/brain/connector.py`)
                # is on while this switch is.
                state = await ha_data._rest_get(session, f"/states/{CONNECTOR_SWITCH}")
                if isinstance(state, dict) and state.get("state") in ("on", "off"):
                    switch = state["state"]
            except Exception as exc:  # noqa: BLE001
                log.debug("connector: no switch: %s", exc)
            try:
                entries, cloud = await ha_data._ws_calls(session, [
                    {"type": "config_entries/get", "domain": "mcp_server"},
                    {"type": "cloud/status"}])
                if entries.get("ok") and isinstance(entries.get("result"), list):
                    set_up = any(isinstance(e, dict)
                                 and e.get("domain") == "mcp_server"
                                 and e.get("state") != "not_loaded"
                                 for e in entries["result"])
                status = cloud.get("result") if cloud.get("ok") else None
                if isinstance(status, dict) and status.get("remote_enabled") \
                        and status.get("remote_domain"):
                    remote = "https://" + str(status["remote_domain"])
            except Exception as exc:  # noqa: BLE001
                log.debug("connector: no config entries: %s", exc)
    except Exception as exc:  # noqa: BLE001
        log.debug("connector: Home Assistant did not answer: %s", exc)
    base = (external or remote or "").rstrip("/")
    https = base.startswith("https://")
    return web.json_response({
        "url": f"{base}/api/mcp" if https else None,
        "external_url": external, "remote_url": remote,
        "mcp_server": set_up,
        "brain_url": f"{base}/api/brain/mcp" if https else None,
        "brain_switch": switch, "brain_switch_entity": CONNECTOR_SWITCH})


CONNECTOR_PANEL_ONLY = ("the Claude connector is switched on and off only "
                        "from the brAIn panel, or by its switch in Home "
                        "Assistant")


async def h_claude_connector_set(request: web.Request) -> web.Response:
    """POST {on: bool}: ⚙ › Features › Claude connector.

    The panel's switch IS the integration's switch: this turns
    `switch.brain_system_claude_connector` on or off through Core, so there
    is one state (the entity's, restored over a restart) and an automation
    that drives the entity and a person at the panel never disagree. Only a
    person at the panel may press it (`person_only`): it opens the house to
    Claude from outside, so a run that reached this port on loopback must not
    be able to open it for itself.
    A switch Home Assistant has not set up yet (no restart since the
    update that added it) is said, not pretended."""
    import ha_data  # noqa: PLC0415

    person_only(request, CONNECTOR_PANEL_ONLY)
    body = await _json_body(request)
    on = body.get("on")
    if not isinstance(on, bool):
        raise web.HTTPBadRequest(text="send {on: true} or {on: false}")
    try:
        exists = await ha_data.entity_exists(CONNECTOR_SWITCH)
    except Exception as exc:  # noqa: BLE001 — said, not raised
        log.info("connector: Home Assistant did not answer: %s", exc)
        raise web.HTTPServiceUnavailable(
            text="Home Assistant did not answer. Try again in a moment.") from None
    if not exists:
        raise web.HTTPConflict(
            text="Restart Home Assistant once (Settings › System › Restart) "
                 "to finish updating brAIn, then switch the connector on.")
    try:
        await ha_data.call_core_service(
            "switch", "turn_on" if on else "turn_off",
            {"entity_id": CONNECTOR_SWITCH})
    except Exception as exc:  # noqa: BLE001
        log.warning("connector: could not switch it %s: %s",
                    "on" if on else "off", exc)
        raise web.HTTPBadGateway(
            text="Home Assistant did not switch the connector. Try again in a moment.") from None
    log.info("Claude connector switched %s from the panel", "on" if on else "off")
    return await h_claude_connector(request)


async def h_conversations_file(request: web.Request) -> web.Response:
    """POST {title, summary}: keep a digest of a conversation had in Claude
    desktop or claude.ai (#1917), so the chat, the terminal and the search
    find it. Asked by the voice pool for the LLM API's
    `brain_file_conversation`, which only Home Assistant's MCP Server is
    offered and only an administrator may call (`llm_api.call_tool`); here,
    the same key the search asks for. Only kept, never acted on."""
    _conversations_gate(request)
    body = await _json_body(request)
    try:
        entry = await asyncio.to_thread(
            conversation_digest.file_elsewhere,
            str(body.get("title") or ""), str(body.get("summary") or ""))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    except OSError as exc:
        log.warning("could not keep a conversation from elsewhere: %s", exc)
        raise web.HTTPServiceUnavailable(
            text="brAIn could not keep that conversation") from None
    return web.json_response({"ok": True, "id": entry["id"]})


# ---- Memory › People and ⚙ › Sources ------------------------------------
#
# One profile per household member (`people.py`, /data/people.json). Who is
# in it is Home Assistant's `person.*` list; who is typing in the chat is
# the ingress request's own user (`X-Remote-User-Id`, which the Supervisor
# sets and a browser cannot), matched to a person by its `user_id`. The
# claude.ai import is read by structure and staged for review; only what
# the person keeps lands, on their profile and in recall.

_PEOPLE_LOCK = threading.Lock()
# Conversations already handed their speaker's profile, so a profile is
# said once per conversation and not on every message.
_PROFILE_GIVEN: "collections.OrderedDict[str, bool]" = collections.OrderedDict()


def _people_change(fn):
    """Read, change and write the people store under one lock (the
    process's, then the file's, which the consolidator's merge takes too)."""
    with _PEOPLE_LOCK:
        return people.change(fn)


def _viewer_person(request: web.Request) -> str | None:
    """The person this request comes from, "" when it cannot be told, or None
    for one no person made: only the ingress proxy says who is signed in, and
    a command inside the add-on is nobody whatever its headers say."""
    if not ownership.from_ingress(request):
        return None
    uid = request.headers.get("X-Remote-User-Id", "")
    if not uid:
        return ""
    try:
        return people.person_for_user(people.load(), uid)
    except Exception:  # noqa: BLE001 — unknown is an answer
        return ""


def _typed_on_the_page(request: web.Request, text: str) -> None:
    """Keep that somebody signed in typed this into Knowledge
    (`people.said_facts`). Nobody's, for a command inside the add-on."""
    by = _viewer_person(request)
    if by is None:
        return
    try:
        _people_change(lambda d: people.remember_told(d, text, by))
    except OSError as exc:
        log.debug("people: could not keep what was typed: %s", exc)


async def _people_sync() -> None:
    """Bring the roster in line with Home Assistant's people. Never raises:
    a house that cannot be read keeps the roster it has."""
    house = await presence_loop_area._presence_read_house()
    persons = people.persons_from_states(house.get("states") or [])
    if not persons:
        return
    if not people.sync(people.load(), persons):
        return
    try:
        await asyncio.to_thread(_people_change,
                                lambda d: people.sync(d, persons))
    except OSError as exc:
        log.info("people: could not save the roster: %s", exc)


def _people_folder_import() -> dict:
    """The household's earlier notes folder, into the profiles: only when
    it holds a line not taken yet, so opening the page writes nothing on
    an ordinary visit. Never raises."""
    try:
        if not people.folder_state(people.load()).get("pending"):
            return {"files": 0, "lines": 0}
        taken = _people_change(people.import_folder)
    except (OSError, ValueError) as exc:
        log.info("people: could not read the earlier notes: %s", exc)
        return {"files": 0, "lines": 0}
    if taken.get("lines"):
        log.info("people: took %d line(s) from %d earlier notes file(s)",
                 taken["lines"], taken["files"])
    return taken


def _on_profile(person: dict, text: str) -> bool:
    """Whether a line of the profile already says this fact: the same words,
    or a rewording as Knowledge folds two (`near_duplicate`). A profile's
    line leaves the name out where a fact opens with it."""
    names = {str(person.get("name") or ""), str(person.get("name") or "").split(" ")[0]}
    said = re.compile("|".join(rf"\b{re.escape(n)}(?:['\u2019]s)?\b" for n in
                               sorted(names - {""}, key=len, reverse=True))
                      or r"(?!)", re.I)

    def bare(words) -> str:
        return " ".join(said.sub(" ", str(words or "")).split())
    rows = [{"subject": "house", "text": bare(ln.get("text"))}
            for ln in person.get("lines") or []]
    want = facts_store.normalize(bare(text))
    return any(facts_store.normalize(r["text"]) == want for r in rows) \
        or facts_store.near_duplicate(rows, bare(text), ["house"]) is not None


def _people_facts(person: dict) -> list[dict]:
    """What Knowledge holds about somebody, as Knowledge lists it, without
    what their profile already says: the profile's line is the one that can
    be edited here."""
    if person.get("closed"):
        return []
    slug = person["id"].split(".", 1)[1]
    got = facts_store.browse(subject=f"person:{slug}|{person['id']}",
                             limit=facts_store.BROWSE_MAX,
                             names=knowledge_area._fact_subject_names())
    out = []
    for row in got["facts"]:
        text = str(row.get("shown") or row.get("text") or "")
        if text and not _on_profile(person, text):
            out.append({"id": row.get("id"), "text": text,
                        "source": row.get("source"), "ts": row.get("ts")})
    return out


def _people_payload(request: web.Request | None = None) -> dict:
    data = people.load()
    staged = data.get("import") or {}
    viewer = _viewer_person(request) if request is not None else None
    if people.closed_to(data, viewer, str(staged.get("person") or "")):
        staged = {}
    everybody = people.view(data, viewer)
    for person in everybody:
        person["facts"] = _people_facts(person)
    return {
        "people": everybody,
        # The earlier notes folder: how much of it is here, and whether
        # every line of every file is (then it can be deleted).
        "folder": people.folder_state(data),
        "sections": [{"key": k, "label": label} for k, label in people.SECTIONS],
        "viewer": viewer or "",
        # Whether whoever is looking may change anything on the page.
        "manage": not people.closed_to(data, viewer),
        "import": {"at": staged.get("at") or 0,
                   "person": staged.get("person") or "",
                   "items": staged.get("items") or []},
        "limits": {"file_mb": people.IMPORT_MAX_BYTES // (1024 * 1024),
                   "paste_chars": people.PASTE_MAX_CHARS},
    }


async def h_people(request: web.Request) -> web.Response:
    await _people_sync()
    await asyncio.to_thread(_people_folder_import)
    return web.json_response(await asyncio.to_thread(_people_payload, request))


async def h_people_speaker(request: web.Request) -> web.Response:
    """Who a conversation is with, for the memory extractor's hook in it
    (`brain-memory-extract.speaker_of`). Never a line of a profile."""
    _conversations_gate(request)
    data = await asyncio.to_thread(people.load)
    session = str(request.query.get("session") or "")
    return web.json_response(
        {"person": (data.get("speakers") or {}).get(session) or ""})


def _people_change_as(request: web.Request, fn):
    """`_people_change` for whoever is asking: a profile is a person's to
    change, and somebody marked as a child changes nobody's, theirs or an
    adult's, whatever the page showed."""
    person_only(request)
    viewer = _viewer_person(request)

    def allowed(data):
        if people.closed_to(data, viewer):
            raise web.HTTPForbidden(reason="only an adult here can change that")
        return fn(data)
    return _people_change(allowed)


async def h_people_add(request: web.Request) -> web.Response:
    """Somebody the household adds itself: a child, or anybody else with no
    person in Home Assistant."""
    body = await _json_body(request)
    try:
        pid = await asyncio.to_thread(
            _people_change_as, request, lambda d: people.add_member(
                d, str(body.get("name") or ""), body.get("child") is True))
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    return web.json_response({"ok": True, "person": pid})


async def h_people_mark(request: web.Request) -> web.Response:
    """Say whether a profile is a child's."""
    pid = request.match_info["pid"]
    body = await _json_body(request)
    try:
        await asyncio.to_thread(
            _people_change_as, request,
            lambda d: people.set_child(d, pid, body.get("child") is True))
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    return web.json_response({"ok": True})


async def h_people_folder_delete(request: web.Request) -> web.Response:
    """Delete the earlier notes files whose every line is on a profile (or
    was removed from one). A file with a line not taken stays."""
    person_only(request)
    await asyncio.to_thread(_people_folder_import)
    out = await asyncio.to_thread(_people_change_as, request, people.delete_folder)
    return web.json_response({"ok": True, **out})


async def h_people_line_add(request: web.Request) -> web.Response:
    pid = request.match_info["pid"]
    body = await _json_body(request)
    try:
        line = await asyncio.to_thread(_people_change_as, request, lambda d: people.add_line(
            d, pid, str(body.get("section") or "notes"),
            str(body.get("text") or ""), source="person",
            origin="added in Memory › People"))
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    return web.json_response({"ok": True, "line": line})


async def h_people_line_edit(request: web.Request) -> web.Response:
    pid, lid = request.match_info["pid"], request.match_info["lid"]
    body = await _json_body(request)
    try:
        line = await asyncio.to_thread(_people_change_as, request, lambda d: people.edit_line(
            d, pid, lid,
            text=body.get("text") if "text" in body else None,
            section=body.get("section") if "section" in body else None))
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    return web.json_response({"ok": True, "line": line})


async def h_people_line_delete(request: web.Request) -> web.Response:
    pid, lid = request.match_info["pid"], request.match_info["lid"]
    gone = await asyncio.to_thread(
        _people_change_as, request, lambda d: people.remove_line(d, pid, lid))
    if gone is None:
        raise web.HTTPNotFound(reason="that line is no longer there")
    return web.json_response({"ok": True, "line": gone})


async def h_people_line_restore(request: web.Request) -> web.Response:
    """Undo of a removal: the line as it was, back on the profile."""
    pid = request.match_info["pid"]
    body = await _json_body(request)
    line = body.get("line") if isinstance(body.get("line"), dict) else {}

    def put(data):
        rec = (data.get("people") or {}).get(pid)
        if rec is None or line.get("section") not in people.SECTION_KEYS \
                or line.get("source") not in people.SOURCES:
            raise ValueError("that line cannot be put back")
        kept = {k: str(line.get(k) or "")[:people.LINE_CHARS]
                for k in ("id", "section", "text", "date", "source", "from")}
        if not kept["text"] or any(ln.get("id") == kept["id"]
                                   for ln in rec.get("lines") or []):
            return kept
        rec.setdefault("lines", []).append(kept)
        return kept

    try:
        out = await asyncio.to_thread(_people_change_as, request, put)
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    return web.json_response({"ok": True, "line": out})


async def h_people_remove(request: web.Request) -> web.Response:
    pid = request.match_info["pid"]
    gone = await asyncio.to_thread(
        _people_change_as, request, lambda d: people.remove_person(d, pid))
    if gone is None:
        raise web.HTTPNotFound(reason="there is no such person")
    return web.json_response({"ok": True, "undo": undo_store.record(
        "profile", person=pid, profile=gone)})


async def h_sources_claude_import(request: web.Request) -> web.Response:
    """A claude.ai export (the file itself as the body) or pasted memory
    (JSON `{text}`), read by structure into candidates for review. The
    body is read in chunks against the import's own cap, so the app's
    1 MiB limit for everything else stands. Nothing leaves the house and
    no model reads it."""
    person_only(request)
    ctype = request.headers.get("Content-Type", "")
    raw, text, name = b"", "", request.query.get("name", "")[:120]
    if ctype.startswith("application/json"):
        body = await _json_body(request)
        text = str(body.get("text") or "")
        pid = str(body.get("person") or "")
    else:
        pid = request.query.get("person", "")
        chunks, size = [], 0
        async for chunk in request.content.iter_chunked(1 << 16):
            size += len(chunk)
            if size > people.IMPORT_MAX_BYTES:
                raise web.HTTPRequestEntityTooLarge(
                    max_size=people.IMPORT_MAX_BYTES, actual_size=size)
            chunks.append(chunk)
        raw = b"".join(chunks)
    if not text.strip() and not raw:
        raise web.HTTPBadRequest(reason="choose the export file or paste memory text")
    pid = pid or _viewer_person(request)
    try:
        items = await asyncio.to_thread(people.extract, raw, text, name)
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))

    def stage(data):
        if pid not in (data.get("people") or {}):
            raise ValueError("choose whose profile this is")
        return people.stage_import(data, items, pid)

    try:
        staged = await asyncio.to_thread(_people_change_as, request, stage)
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    return web.json_response({"ok": True, "import": staged})


async def h_sources_claude_keep(request: web.Request) -> web.Response:
    """Keep the ticked candidates: on the person's profile, and in recall
    as that person's own facts (the memory inbox, `person:` subject, so
    the facts store and the consolidator take them like a line typed into
    Knowledge). Everything not ticked is dropped."""
    body = await _json_body(request)
    ids = body.get("ids") if isinstance(body.get("ids"), list) else []
    pid = str(body.get("person") or "")

    def keep(data):
        who = pid or (data.get("import") or {}).get("person") or ""
        if who not in (data.get("people") or {}):
            raise ValueError("choose whose profile this is")
        return who, people.keep_import(data, ids, who)

    try:
        who, kept = await asyncio.to_thread(_people_change_as, request, keep)
    except ValueError as exc:
        raise web.HTTPBadRequest(reason=_refusal(exc))
    subject = "person:" + who.split(".", 1)[1]
    for line in kept:
        await _submit_memory(line["text"], source="person", subject=subject)
    return web.json_response({"ok": True, "kept": len(kept)})


async def h_sources_claude_drop(request: web.Request) -> web.Response:
    await asyncio.to_thread(_people_change_as, request,
                            lambda d: d.update({"import": {}}))
    return web.json_response({"ok": True})


def _profile_for(session_id: str, speaker: str) -> str:
    """The speaker's profile for this conversation, once, and the record
    of who it is with (the memory extractor reads it). "" otherwise."""
    if not session_id or not speaker:
        return ""
    data = people.load()
    if (data.get("speakers") or {}).get(session_id) != speaker:
        try:
            _people_change(
                lambda d: people.remember_speaker(d, session_id, speaker))
            data = people.load()
        except OSError as exc:
            log.debug("people: could not record the speaker: %s", exc)
    if session_id in _PROFILE_GIVEN:
        return ""
    _PROFILE_GIVEN[session_id] = True
    while len(_PROFILE_GIVEN) > CHAT_CONTEXT_SESSIONS:
        _PROFILE_GIVEN.popitem(last=False)
    return "\n\n".join(filter(None, (people.prompt_block(data, speaker),
                                     people.others_block(data, speaker))))


# ---- Memory › Knowledge › What brAIn brings ---------------------------
#
# What each kind of run is handed and may look up, read off the builders
# that make it (`context_map`). Texts go to `context_map.report` to be
# measured and never leave this process: the route answers with names,
# sizes and where each thing is changed. Nothing here calls Home
# Assistant or Claude — the measured-house block is reported by its cap.

def _context_sources() -> dict:
    import ha_data  # noqa: PLC0415 — the server imports it where it is used
    src: dict = {}

    def read(fn, default=""):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 — a part that will not read
            log.debug("context map: %s", exc)   # is a part of size nothing
            return default

    src["identity"] = voice_area.CHAT_IDENTITY + "\n\n" + (
        voice_area.DEVELOPMENT_MODE_ON if voice_area.development_mode() else voice_area.DEVELOPMENT_MODE_OFF) + (
        "\n\n" + voice_area.YOLO_MODE_ON if yolo_mode() else "")
    src["personality"] = voice_area._personality_lines()
    src["said_lately"] = voice_area._chat_said_lines()
    # Off is not "none set": the page says which (⚙ › Features).
    src["personality_on"] = read(personality.enabled, True)
    src["house_now"] = "; ".join(read(voice_area._chat_house_lines, []))
    src["claude_md"] = read(lambda: Path(ha_data.CONTEXT_FILE).read_text(
        encoding="utf-8", errors="replace"))
    src["context_hook"] = bool(chat_session.conversation_settings())
    src["chat_context_chars"] = CHAT_CONTEXT_CHARS
    src["recent_conversations_chars"] = conversation_digest.BLOCK_MAX_CHARS
    src["mcp_tools"] = context_map.mcp_tool_names()
    src["analyst_tools"] = list(engine.ANALYST_TOOLS)
    src["gather_mode"] = read(eff_gather_mode, "search")
    src["card_rules"] = (ANALYST_SYSTEM if src["gather_mode"] == "search"
                         else SYSTEM_PROMPT)
    src["card_memory_cap"] = read(lambda: min(
        ha_data.memory_budget(), facts_store.RETRIEVAL_CHARS * 2), 0)
    src["card_memory_head"] = ha_data.FACTS_HEAD_CHARS
    src["card_context_chars"] = ha_data.CONTEXT_CHARS
    src["house_chars"] = HOUSE_CHARS
    src["learned"] = (read(knowledge_store.prompt_block) + "\n\n"
                      + read(personality.identity_line)).strip()
    src["findings"] = read(findings_store.prompt_block)
    src["guesses"] = read(hypotheses.prompt_block)
    src["retrieval_chars"] = facts_store.RETRIEVAL_CHARS
    src["memory_head_chars"] = card_runs_area.MEMORY_HEAD_CHARS
    src["first_look_rules"] = resident.FIRST_LOOK_SYSTEM
    src["investigate_rules"] = read(resident.investigate_system)
    src["overnight_rules"] = sre.SYSTEM
    # What a writer run is handed for its wording (`_voiced`), and the
    # nightly reflection's own inputs, by the caps its builder holds.
    src["voice_block"] = read(personality.voice_block)
    src["said_rules"] = "\n\n".join(
        (brief.SYSTEM, weekly.SYSTEM, dispatch.SYSTEM))
    src["reflection_rules"] = presence.SYSTEM
    src["voice_persona_chars"] = personality.VOICE_PERSONA_CHARS
    src["learned_chars"] = personality.LEARNED_MAX
    src["exchange_bytes"] = presence.EXCHANGES_BYTES
    src["reflection_person_chars"] = presence.PROMPT_TOUCHES * (
        presence.TEXT_CHARS + 60)
    src["reflection_occasion_chars"] = 6 * 120
    src["tuning_chars"] = presence.PROMPT_TUNING * (
        2 * presence.TUNING_CHARS + 40)
    src["document_bytes"] = context_map.size(_read_shared_memory())
    src["facts"] = read(facts_store.count, 0)
    src["waiting"] = read(knowledge_area._inbox_pending, 0)
    src["filed_at"] = read(knowledge_area._last_consolidated, 0)
    # The voice worker's prompt, from its own builder and the files the
    # pool reads (`assist-worker-pool.py` refresh_memory / get_area_map).
    voice = context_map.voice_module()
    memory_dir = SHARED_MEMORY_FILE.parent
    summary = memory_dir / "voice.md"
    src["voice_summary"] = context_map.read_size(summary) > 0
    src["voice_memory"] = context_map.read_size(
        summary if src["voice_summary"] else SHARED_MEMORY_FILE,
        context_map.VOICE_MEMORY_BYTES)
    area_map = Path(os.environ.get("BRAIN_SHARED_DIR", "/config/.brain")) \
        / "cache" / "area_map.txt"
    src["voice_map"] = context_map.read_size(area_map,
                                             context_map.VOICE_MAP_BYTES)
    if voice is not None:
        def names() -> str:
            import brain_voice_names  # noqa: PLC0415 — found beside `voice`
            return voice.names_block(brain_voice_names.load(), read(
                lambda: area_map.read_text(encoding="utf-8")))

        src["voice_names"] = context_map.size(read(names))
        src["voice_personality"] = read(voice.household_personality)
        src["voice_rules"] = context_map.size(read(lambda: voice.system_prompt(
            learning=True, household="")))
        src["voice_request_cap"] = (voice.PROMPT_MAX + voice.NAME_MAX * 4
                                    + voice.PRIOR_MAX * voice.PRIOR_TURNS)
    return src


async def h_memory_context(request: web.Request) -> web.Response:
    """What brAIn brings to each kind of run (`context_map.report`)."""
    src = await asyncio.to_thread(_context_sources)
    return web.json_response(context_map.report(src))


async def h_own(request: web.Request) -> web.Response:
    """Hand files under /config to the claude user — `brain own` and the
    edit hook ask here, so nobody is ever asked to run sudo chown.

    Loopback only, read off the socket (`ownership.from_loopback`): the
    panel is root, and an ingress page has no business asking it to chown
    anything. What may be handed over, and how it is checked, is
    `ownership.own`'s; every path gets its own answer.
    """
    if not ownership.from_loopback(request):
        return web.json_response({"error": ownership.LOOPBACK_ONLY},
                                 status=403)
    body = await _json_body(request)
    try:
        answer = await asyncio.to_thread(ownership.own, body.get("paths"),
                                         bool(body.get("recursive")))
    except ownership.Refused as exc:
        return web.json_response({"error": str(exc)}, status=exc.status)
    return web.json_response(answer)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/memory/context", h_memory_context)
    app.router.add_post("/api/terminal/open", h_terminal_open)
    app.router.add_get("/api/people", h_people)
    app.router.add_get("/api/people/speaker", h_people_speaker)
    app.router.add_post("/api/people", h_people_add)
    app.router.add_put("/api/people/{pid}", h_people_mark)
    app.router.add_post("/api/people/{pid}/lines", h_people_line_add)
    app.router.add_post("/api/people/{pid}/lines/restore", h_people_line_restore)
    app.router.add_put("/api/people/{pid}/lines/{lid}", h_people_line_edit)
    app.router.add_delete("/api/people/{pid}/lines/{lid}", h_people_line_delete)
    app.router.add_delete("/api/people/{pid}", h_people_remove)
    app.router.add_post("/api/people-folder/delete", h_people_folder_delete)
    app.router.add_post("/api/sources/claude/import", h_sources_claude_import)
    app.router.add_post("/api/sources/claude/keep", h_sources_claude_keep)
    app.router.add_post("/api/sources/claude/drop", h_sources_claude_drop)
    app.router.add_get("/api/instructions", h_instructions)
    app.router.add_get("/api/instructions/{key}", h_instruction_get)
    app.router.add_put("/api/instructions/{key}", h_instruction_put)
    app.router.add_delete("/api/instructions/{key}", h_instruction_reset)
    app.router.add_post("/api/instructions/{key}/seen", h_instruction_seen)
    app.router.add_post("/api/chat/context", h_chat_context)
    app.router.add_get("/api/conversations/search", h_conversations_search)
    app.router.add_post("/api/conversations/file", h_conversations_file)
    app.router.add_get("/api/claude-connector", h_claude_connector)
    app.router.add_post("/api/claude-connector", h_claude_connector_set)
    app.router.add_post("/api/own", h_own)
