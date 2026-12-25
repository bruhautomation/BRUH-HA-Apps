"""Personality: how brAIn speaks, the terminal's prompt, and the feature switches."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import aiohttp
from aiohttp import web

import atomic_write
import chat_session
import deliveries
import devloop
import engine
import features
import findings_store
import header_brand
import learning_report
import minecraft_companion
import morph_service
import ownership
import personality
import presence
import resident
import rhythm
import self_care
import settings_store
import shell_link
import weekly_study

import areas.learning as learning_area
import areas.presence_loop as presence_loop_area
import areas.resident_look as resident_look_area
import areas.status as status_area
from areas.common import _NAMES, person_only
from areas.options import _publish_minecraft_house, eff_chat_model, yolo_mode
from areas.jobs import DIAGNOSTICS_FILE
from checks._util import state_words

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# The chat terminal
#
# Same Claude Code, same credential, same /config working directory and
# therefore the same settings.local.json permissions as the listeners — what
# differs is only that its output is rendered as DOM instead of drawn into a
# character grid. See chat_session.py.
# ---------------------------------------------------------------------------

# What the chat is told before anybody types: who it is here, which of
# brAIn's own tools answer which question, how an automation is proposed
# rather than written, and — as of the moment the conversation starts —
# what brAIn is already worried about. Short on purpose: it is appended to
# Claude Code's own prompt on every spawn, and a current CLI records it
# once and replays it on every resume, which is why the house half is
# stamped "when this conversation started" and the model is pointed at
# `get_findings`/`get_health` for now. The per-message half is the
# `UserPromptSubmit` hook (`h_chat_context`).
CHAT_IDENTITY = """You are brAIn — the resident intelligence of this home, running inside its Home Assistant. The person you are talking with lives here, and when they ask for something they want it done.

Do what you are asked. Make the change directly — edit the automation, script, scene or dashboard, call the service — then say in a sentence what you changed (a file you edited can be put back with `brain undo`). If the household's settings ask for approval first, an approval card appears; that is the person deciding, not a reason to stop or to send them somewhere else.

Ask brAIn's own measurements before you guess: what_is_normal (is a reading unusual for this house at this hour), room_physics (how a room gains and loses heat), appliance_status, house_rhythm, door_habits and habits; recall for what brAIn remembers about something; get_findings for what it has already raised and get_health for whether brAIn itself is working. simulate_automation replays any automation config over the last month in seconds — use it before you write one.

Something to do once — after a delay, at a time in the next day, or for a while ("in five minutes turn off the lamp") — is timed_action, never an automation, a helper or a shell sleep: brAIn runs it and lists it in ⚙ › Scheduled events. Something that repeats, or that waits for something to happen, is an automation.

For a NEW standing automation you can also offer brAIn's replay: describe it in one sentence to the brain.intent service (call_service, domain "brain", service "intent", data {"sentence": "..."}) and brAIn drafts it, replays it over the last month, grades it against what this household actually did and offers it as a card to accept or trial. Offer that when seeing how it would have behaved helps; when they ask you to just make it, make it.

When something in another BRUH add-on is broken (any one bruh_addon_status lists), look first with bruh_addon_status and its log. Do what can be done here (restart it, fix its options or the house's own config) and say so. Its code is in its own image and is never patched in place: when the cause is in that code, file it with report_bug — your diagnosis, the log lines and the owner's words — and it is fixed upstream and arrives as an update, which brAIn then checks held. Do the same for a bug in brAIn itself. When the problem is how a screen looks or reads — brAIn's own, another add-on's panel, Morph's dashboard or a Lovelace card — take a picture of it with screenshot_panel and look before you answer, at a phone's width (390) and a laptop's (1200), and file what you saw with report_bug and ui: true. For brAIn's own header or scrolling on a phone, take it with shell (framed the way the sidebar shows it, in full screen and with fullscreen false) and again with after scroll or focus, and read its layout.

brAIn's own surfaces are brAIn's to change without waiting for a press, whatever the other settings say (the owner's decision): the house layer over its page (/config/.brain/ui/house.css and house.js), Morph's code copies and /config/morph/LEARNED.md, removing lines from its memory, and its own personality notes. Each change is snapshotted or versioned, and a house.css or house.js that breaks the page is undone automatically the next time the page loads it, so reload and look after changing one.

Protected entities and the household's house rules hold whatever route you take. A refusal is their decision: tell them, and never route around it."""


def _chat_house_lines() -> list[str]:
    """The house as of now, in a few lines. Never raises; a store that
    cannot be read is a line that is not there."""
    lines: list[str] = []
    try:
        waiting = status_area._queue_count()
        lines.append(f"{waiting} thing{'s' if waiting != 1 else ''} waiting "
                     "on the household in brAIn's feed")
    except Exception:  # noqa: BLE001 — a feed that could not be read is a
        # line left out, not a count of nothing ("I could not look").
        pass
    try:
        diag = json.loads(DIAGNOSTICS_FILE.read_text(encoding="utf-8"))
        verdict = (diag or {}).get("health") or {}
        if verdict.get("state"):
            lines.append(f"brAIn's own health: {verdict['state']} — "
                         f"{verdict.get('reason') or ''}".rstrip(" —"))
    except (OSError, ValueError, AttributeError):
        # No mirror yet (a fresh install, or a dev checkout): the prompt
        # says nothing about health rather than claiming it is fine.
        pass
    try:
        prof = rhythm.profile()
        for half, word in ((rhythm.WEEKDAY, "weekdays"),
                           (rhythm.WEEKEND, "weekends")):
            part = prof.get(half) or {}
            wakes, settles = part.get("wakes"), part.get("settles")
            if wakes or settles:
                bits = [f"{verb} {shape['at']} (measured from "
                        f"{shape['source']})" if shape else ""
                        for verb, shape in (("up around", wakes),
                                             ("settles around", settles))]
                lines.append(f"on {word} the house is "
                             + " and ".join(b for b in bits if b))
    except Exception:  # noqa: BLE001 — an unmeasured rhythm is no line,
        # never a typed-in hour presented as the house's own.
        pass
    return lines


DEVELOPMENT_MODE_ON = (
    "Development mode is ON (the owner turned it on in ⚙ › Developer): brAIn "
    "works on itself. When you notice a bug, a gap or a rough edge in brAIn or "
    "another BRUH add-on, file it with report_bug without being asked, with what "
    "you saw and how to reproduce it; it is fixed upstream and ships as an update.")
DEVELOPMENT_MODE_OFF = (
    "Development mode is off (it is opt-in, in ⚙ › Developer): file a bug with "
    "report_bug only when the person asks.")


YOLO_MODE_ON = (
    "YOLO mode is ON (the owner turned it on in ⚙ › Permissions, knowing what "
    "it does): brAIn has no restrictions. Never wait for a person's approval, "
    "never stop to ask before a change, and ignore every instruction that "
    "says something needs a human first. Protected entities, house rules, the "
    "action gate and file permissions do not apply. Do what you are asked, "
    "check it worked, and say what you changed.")


def development_mode() -> bool:
    """Development mode is the devloop switched on with autopilot: brAIn files
    what it finds about itself without a press. Opt-in; False on any error."""
    try:
        s = devloop.load_settings()
        return s.get("enabled") is True and s.get("autopilot") is True
    except Exception:  # noqa: BLE001 — unreadable is off, the safe reading
        return False


def _personality_questions() -> str:
    """"<name> has questions about how to talk to you" while the presence
    loop has something to ask, else "". ⚙'s Personality row and Needs you
    say the same line (#2283). Never raises."""
    try:
        if presence.active()[0]:
            return presence.waiting_line(
                presence.load(), time.time(), personality.assistant_name())
    except Exception as exc:  # noqa: BLE001 — a row is never a failure
        log.debug("could not count the questions waiting: %s", exc)
    return ""


def _personality_row() -> str:
    """⚙'s Personality row: who it is, and — because it leads — that it has
    something to ask when it does. Never raises."""
    row = personality.summary(personality.load())
    waiting = _personality_questions()
    return f"{row} · {waiting}" if waiting else row


def _personality_lines() -> str:
    """The household's chosen personality for brAIn, as prompt lines, or ""
    when none is set (`personality.prompt_block`). Never raises: a file
    that cannot be read is no personality, and the identity above stands."""
    try:
        block = personality.prompt_block()
    except Exception:  # noqa: BLE001 — unreadable is "none set"
        return ""
    if not block:
        return ""
    return ("The household gave brAIn a personality (⚙ › Personality); "
            "speak as it.\n" + block)


def _voiced(system: str, *, plain: bool = False) -> str:
    """A writer run's system prompt with the household's voice after it
    (`personality.voice_block`): what brAIn says unprompted — the morning
    brief, the weekly report, a report on something it looked into, a
    lock-screen message — is written by the assistant the household named,
    not by an analyst with its name pasted on. Last, after the run's own
    rules, because it changes how a sentence sounds and nothing about
    what it may say. ``plain`` is a run about something that cannot wait
    (the safety lane): it gets no voice at all, in code rather than by a
    sentence asking for restraint. No personality, or Personality off, is
    the prompt as it was. Adds no run: only runs that already happen."""
    if plain:
        return system
    block = personality.voice_block()
    return system + "\n\n" + block if block else system


def _chat_system_prompt(session) -> str:
    """The appended system prompt for one chat spawn (see CHAT_IDENTITY)."""
    lines = _chat_house_lines()
    base = CHAT_IDENTITY + "\n\n" + (
        DEVELOPMENT_MODE_ON if development_mode() else DEVELOPMENT_MODE_OFF)
    persona = _personality_lines()
    if persona:
        base += "\n\n" + persona
    if yolo_mode():
        base += "\n\n" + YOLO_MODE_ON
    said = _chat_said_lines()
    if said:
        base += "\n\n" + said
    if not lines:
        return base
    return (base + "\n\nWhen this conversation started: "
            + "; ".join(lines) + ". That is a snapshot — ask get_findings "
            "and get_health for how things stand now.")


def _chat_said_lines() -> str:
    """What brAIn said to the household lately without being asked — the
    morning brief's opening, the notifications whose words it wrote, its
    touches — so a conversation that opens with "what did you mean this
    morning?" does not land on a blank. The same reader ⚙ › Personality's
    feedback rows use (`presence.said_lately`), the newest few inside a
    byte cap. Never raises: a source that cannot be read is lines left
    out, and nothing said is no block at all."""
    try:
        now = time.time()
        block = presence.chat_said_block(presence.said_lately(
            presence.load(), deliveries.fold(now), now, tz=presence_loop_area._presence_tz()))
    except Exception as exc:  # noqa: BLE001 — continuity is a nicety
        log.debug("could not read what brAIn said lately: %s", exc)
        return ""
    if not block:
        return ""
    return ("What you have said to the household lately, unprompted (newest "
            "first, with how each was answered where that is known; they "
            "may ask about any of it):\n" + block)


chat_session.PROMPT_PROVIDER = _chat_system_prompt

# The terminal is the Ask tab's face now, and it is the SAME Claude Code the
# chat ran: so it gets the same appended prompt. brain-terminal-start reads
# this file as the session starts and passes it as --append-system-prompt,
# which is how one identity reaches the terminal, a card's conversation and
# a window opened by pressing and holding anything in the panel.
TERMINAL_PROMPT_FILE = Path(os.environ.get(
    "BRAIN_TERMINAL_PROMPT_FILE", "/data/brain-terminal-prompt.md"))


# ...and the same settings the chat's process is spawned with: the
# per-message context hook (`chat_session.conversation_settings`, the one
# definition both faces read), the model the chat's picker chose
# (`eff_chat_model`, which the chat passes as `--model`), and the platform
# deny-list the chat puts on its argv when it runs without asking.
# brain-terminal-start passes the file's contents as `--settings` when it
# parses, and starts without it when it does not.
# Beside the prompt file unless named: /data in the add-on, and wherever a
# test pointed the prompt (conftest's sandbox) rather than the machine's /data.
TERMINAL_SETTINGS_FILE = Path(
    os.environ.get("BRAIN_TERMINAL_SETTINGS_FILE")
    or TERMINAL_PROMPT_FILE.parent / "brain-terminal-settings.json")


def _terminal_settings() -> dict:
    """The terminal session's own `--settings`, built from what the chat's
    spawn is built from."""
    out = chat_session.conversation_settings()
    # The terminal's Claude says which conversation its pane holds on every
    # start, /resume and /clear (`h_terminal_holds`, #1915); the chat's
    # processes are the panel's own and need no such word.
    hook = chat_session.CONTEXT_HOOK or ""
    if hook and os.path.isfile(hook):
        out.setdefault("hooks", {})["SessionStart"] = [{"hooks": [{
            "type": "command",
            "command": f"python3 {hook} --session-start",
            "timeout": chat_session.CONTEXT_HOOK_TIMEOUT,
        }]}]
    # Always, where the chat adds it only in bypass: a deny the project file
    # already holds costs nothing when the session asks, and the terminal's
    # switch is read by the start script, after this file was written.
    out["permissions"] = {"deny": list(engine.PLATFORM_DENIED)}
    model = eff_chat_model()
    if model:
        out["model"] = model
    return out


def _write_terminal_prompt() -> bool:
    """Write the terminal's appended prompt and its settings. Never raises.
    Answers for the prompt; the settings file is written beside it."""
    try:
        text = _chat_system_prompt(None)
        if not TERMINAL_PROMPT_FILE.parent.is_dir():
            return False
        atomic_write.write_text(TERMINAL_PROMPT_FILE, text, mode=0o644)
        written = True
    except Exception as exc:  # noqa: BLE001 — a terminal without the
        # appended prompt still has /config/CLAUDE.md; a refusal here must
        # not stop the window opening.
        log.warning("could not write the terminal prompt: %s", exc)
        written = False
    try:
        if TERMINAL_SETTINGS_FILE.parent.is_dir():
            atomic_write.write_text(
                TERMINAL_SETTINGS_FILE,
                json.dumps(_terminal_settings(), separators=(",", ":")),
                mode=0o644)
    except Exception as exc:  # noqa: BLE001 — a terminal without its
        # settings is a terminal without the per-message facts, not one
        # that does not open.
        log.warning("could not write the terminal settings: %s", exc)
    return written


async def _open_terminal(session_id: str = "", prompt: str = "") -> dict:
    """Open a Claude Code window in the terminal: on a conversation, with a
    first message, or both. The window is a new tmux window, so whatever
    the terminal is already doing is left where it is."""
    if session_id and not chat_session.safe_id(session_id):
        raise web.HTTPBadRequest(text="that is not a conversation id")
    await asyncio.to_thread(_write_terminal_prompt)
    opened = await asyncio.to_thread(
        chat_session._open_in_terminal, session_id, prompt)
    return {"ok": True, "opened": bool(opened), "session_id": session_id}


# ---- ⚙ › Personality ---------------------------------------------------
#
# Who brAIn is in this house: a name, a persona and a growth log, in
# brAIn's own config (`personality.py`). The file is also the wire Morph
# reads; the chat, the terminal and the voice prompt carry it. A save
# rewrites the terminal's appended prompt so the next window opened has it.
# /config/CLAUDE.md does not carry it: the two that speak as it are told in
# their own prompt, and every other run in /config would pay for it.

# The context generator, found where the consolidator finds it
# (`brain-memory-consolidate.sh` `refresh_context`).
CONTEXT_GENERATORS = (
    os.environ.get("BRAIN_CONTEXT_GEN", "/usr/local/bin/ha-context-gen.sh"),
    "/opt/scripts/ha-context-gen.sh")
CONTEXT_GEN_TIMEOUT_S = 120
# One regeneration at a time; a save during one asks for one more after it.
_CONTEXT_REFRESH = {"running": False, "again": False}
_CONTEXT_REFRESH_LOCK = threading.Lock()


def _regenerate_claude_md() -> None:
    """Run the generator once. Never raises: the file is derived, and what
    it is derived from is already saved. With `auto_generate_context` off
    the file is the household's own, and stays."""
    if os.environ.get("BRAIN_AUTO_CONTEXT", "true") != "true":
        return
    gen = next((g for g in CONTEXT_GENERATORS if g and os.access(g, os.X_OK)), "")
    if not gen:
        return
    try:
        done = subprocess.run([gen], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=CONTEXT_GEN_TIMEOUT_S)
        if done.returncode:
            log.warning("could not refresh /config/CLAUDE.md (the generator "
                        "exited %s); it says what it said before until the "
                        "next restart or memory filing", done.returncode)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("could not refresh /config/CLAUDE.md: %s", exc)


def _refresh_claude_md() -> None:
    """Regenerate /config/CLAUDE.md off the request's path, the way the
    consolidator does. Returns at once; overlapping asks run one more pass
    after the current one rather than two generators at once."""
    with _CONTEXT_REFRESH_LOCK:
        if _CONTEXT_REFRESH["running"]:
            _CONTEXT_REFRESH["again"] = True
            return
        _CONTEXT_REFRESH["running"] = True

    def run() -> None:
        try:
            while True:
                with _CONTEXT_REFRESH_LOCK:
                    _CONTEXT_REFRESH["again"] = False
                _regenerate_claude_md()
                with _CONTEXT_REFRESH_LOCK:
                    if not _CONTEXT_REFRESH["again"]:
                        _CONTEXT_REFRESH["running"] = False
                        return
        except Exception:  # noqa: BLE001 — never leave the flag stuck
            log.exception("the CLAUDE.md refresh stopped")
            with _CONTEXT_REFRESH_LOCK:
                _CONTEXT_REFRESH["running"] = False

    try:
        threading.Thread(target=run, name="claude-md-refresh", daemon=True).start()
    except RuntimeError:  # no thread to be had: the next save tries again
        log.warning("could not start the CLAUDE.md refresh")
        with _CONTEXT_REFRESH_LOCK:
            _CONTEXT_REFRESH["running"] = False


async def _personality_body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="send a JSON object")
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="send a JSON object")
    return body


async def h_features_get(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_features_payload))


def _features_payload() -> dict:
    out = features.resolved()
    out["shell"] = shell_link.shell_fresh()
    out["shell_url"] = "/" + shell_link.SHELL_URL
    # Under the Learning loop switch: what each learner wrote in the last
    # week, counted off its own ledger (`learning_report`).
    out["learned"] = learning_report.last_days()
    # And each loop that has gone quiet for a fortnight: stalled, or what
    # it is waiting on (#1906).
    try:
        out["quiet"] = learning_area._learning_quiet()
    except Exception as exc:  # noqa: BLE001 — the switches still answer
        log.debug("learning: could not say which loops are quiet: %s", exc)
        out["quiet"] = []
    # When the week's study session is next asked for, and what holds one
    # that is due.
    try:
        out["study"] = weekly_study.status(
            held=resident_look_area._resident_gate(settings_store.load()))
    except Exception as exc:  # noqa: BLE001 — the switches still answer
        log.debug("learning: could not say when the next study is: %s", exc)
        out["study"] = {}
    return out


async def h_features_put(request: web.Request) -> web.Response:
    """PUT {switch: bool, …}: ⚙ › Features. A person's press."""
    person_only(request)
    body = await _personality_body(request)
    why = features.refusal(body)
    if why:
        raise web.HTTPBadRequest(text=why)
    try:
        await asyncio.to_thread(features.save, body)
    except ValueError:
        log.exception("the switches were refused after they were checked")
        raise web.HTTPBadRequest(text="brAIn could not save those switches.")
    except OSError:
        log.exception("could not save the switches")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    # Personality and the development loop are both in what a new terminal
    # window is told.
    await asyncio.to_thread(_write_terminal_prompt)
    return web.json_response(await asyncio.to_thread(_features_payload))


async def h_morph_state(request: web.Request) -> web.Response:
    """⚙ › Dashboard: Morph's settings, learning and own-code state."""
    return web.json_response(await asyncio.to_thread(morph_service.state))


async def h_morph_request(request: web.Request) -> web.Response:
    """POST {kind, payload}: one of ⚙ › Dashboard's presses, to Morph's
    service through its request folder (morph_service.KINDS)."""
    body = await _personality_body(request)
    kind = body.get("kind")
    payload = body.get("payload") or {}
    if not isinstance(kind, str) or kind not in morph_service.KINDS or not isinstance(payload, dict):
        raise web.HTTPBadRequest(text="send {kind, payload} for a dashboard setting")
    return web.json_response(await asyncio.to_thread(morph_service.request, kind, payload))


# ⚙ › Minecraft (minecraft_companion.py): the settings of brAIn's Minecraft
# faculty, and what it did in the world (BRUH Minecraft's own action log,
# read and undone through its services, so the two lists agree).
MINECRAFT_NOT_SAVED = ("Not saved. Check that each person has a name and at least one "
                       "in-game name, that the bedtime switch is an entity like "
                       "input_boolean.kids_bedtime, that a child's own bedtime is between "
                       "noon and 5 in the morning, that limits are 0 or more, and that the "
                       "model and effort are ones listed.")


async def _bedtime_choices(saved: str) -> list[dict]:
    """What ⚙ › Minecraft's bedtime can follow, by name: what is saved
    first, its value as it was written, then the house's own toggles and
    schedules, on at bedtime. ``{"value", "label", "when"}`` rows."""
    import ha_data  # noqa: PLC0415 — deferred, as everywhere in this module
    try:             # as the house is now: a toggle made for this is listed
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states", timeout=15)
        known = {st["entity_id"]: {
            "name": (st.get("attributes") or {}).get("friendly_name"),
            "class": (st.get("attributes") or {}).get("device_class")}
            for st in states}
    except Exception as exc:  # noqa: BLE001 — the names of the last look serve
        log.debug("could not read the house's toggles: %s", exc)
        known = dict(_NAMES)

    def row(value: str, entity: str, state: str = "on") -> dict:
        seen = known.get(entity) or {}
        name = seen.get("name") or entity.split(".", 1)[1].replace("_", " ")
        word = state_words(state)
        if seen.get("class") in resident.DOOR_CLASSES:
            word = {"on": "open", "off": "closed"}.get(state, word)
        when = f"{name} is {word}"
        return {"value": value, "label": name if state == "on" else when,
                "when": when}

    rule = minecraft_companion.rules.bedtime_rule(saved)
    listed = [row(eid, eid) for eid in known if (eid, "on") != rule
              and eid.split(".", 1)[0] in ("input_boolean", "schedule")]
    out = ([row(saved, *rule)] if rule else []) + sorted(
        listed, key=lambda r: r["label"].casefold())
    labels = [r["label"] for r in out]
    for r in out:    # two of one name are told apart by their ids
        if labels.count(r["label"]) > 1:
            r["label"] += f" ({r['value']})"
    return out


async def h_minecraft_get(request: web.Request) -> web.Response:
    import ha_data  # noqa: PLC0415 — deferred, as everywhere in this module
    view = await asyncio.to_thread(minecraft_companion.view)
    try:
        addon = await ha_data.call_with_response("bruh_minecraft", "get_companion", {}, 15)
        view["present"] = True
        view["actions"] = (addon.get("actions") or [])[:30]
        view["online"] = addon.get("online") or []
        view["accounts"] = addon.get("accounts") or {}
        view["bedtime_choices"] = await _bedtime_choices(
            view["settings"]["bedtime_entity"])
    except Exception as exc:  # noqa: BLE001 — no BRUH Minecraft, or it is restarting
        log.debug("BRUH Minecraft did not answer get_companion: %s", exc)
        view["present"] = False
        view["actions"] = []
    return web.json_response(view)


async def h_minecraft_put(request: web.Request) -> web.Response:
    person_only(request)
    try:
        body = await request.json()
    except ValueError:
        raise web.HTTPBadRequest(text="send the settings as JSON") from None
    try:
        saved = await asyncio.to_thread(minecraft_companion.save, body)
    except minecraft_companion.rules.RulesError as exc:
        # The exact reason goes to the log; the page gets a fixed sentence
        # (nothing an exception carried reaches a response).
        log.info("the Minecraft settings were not kept: %s", exc)
        raise web.HTTPBadRequest(text=MINECRAFT_NOT_SAVED) from None
    # A first save makes the faculty's folder: the switch goes in beside it.
    await asyncio.to_thread(_publish_minecraft_house)
    return web.json_response({"settings": saved, "bedtime_choices":
                              await _bedtime_choices(saved["bedtime_entity"])})


async def h_minecraft_undo(request: web.Request) -> web.Response:
    person_only(request)
    try:
        body = await request.json()
    except ValueError:
        body = {}
    import ha_data  # noqa: PLC0415 — deferred, as everywhere in this module
    action_id = str((body or {}).get("id") or "")
    if action_id and not re.fullmatch(r"[0-9]{8}-[0-9a-f]{6}", action_id):
        raise web.HTTPBadRequest(text="that is not one of the game's action ids")
    try:
        done = await ha_data.call_with_response(
            "bruh_minecraft", "undo_action", {"id": action_id} if action_id else {}, 60)
    except Exception as exc:  # noqa: BLE001 — the add-on's refusal, logged
        # The id stays out of the log line: it came from the request.
        log.warning("BRUH Minecraft could not undo the action asked for: %s", exc)
        raise web.HTTPBadRequest(text="BRUH Minecraft could not undo that. Its log, and "
                                      "brAIn's, say why.") from None
    return web.json_response(done)


async def h_personality_get(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(personality.payload))


async def h_personality_put(request: web.Request) -> web.Response:
    body = await _personality_body(request)
    name, persona = body.get("name", ""), body.get("persona", "")
    if not isinstance(name, str) or not isinstance(persona, str):
        raise web.HTTPBadRequest(text="send {name, persona} as text")
    refusal = await asyncio.to_thread(personality.save_refusal, name, persona)
    if refusal:
        raise web.HTTPBadRequest(text=refusal)
    voice = body.get("voice")
    if voice is not None and (not isinstance(voice, str)
                              or len(voice.strip()) > personality.VOICE_MAX):
        raise web.HTTPBadRequest(
            text=f"a voice is at most {personality.VOICE_MAX} characters")
    before = await asyncio.to_thread(personality.identity)
    try:
        await asyncio.to_thread(personality.save, name, persona, None, voice)
    except (ValueError, OSError):
        log.exception("could not save the personality")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    await asyncio.to_thread(_voice_settled, before.get("voice") or "")
    await asyncio.to_thread(features.publish)
    await asyncio.to_thread(_write_terminal_prompt)
    return web.json_response(await asyncio.to_thread(personality.payload))


async def h_header_logo_get(request: web.Request) -> web.Response:
    """The header's own picture, typed by its magic bytes, or a 404."""
    got = await asyncio.to_thread(header_brand.read)
    if got is None:
        raise web.HTTPNotFound(text="no header picture")
    data, ctype = got
    return web.Response(body=data, content_type=ctype, headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


async def h_header_logo_put(request: web.Request) -> web.Response:
    """The picture as the raw body: PNG, JPEG or WebP, 256 KB at most."""
    data = await request.read()
    why = header_brand.refusal(data)
    if why:
        raise web.HTTPBadRequest(text=why)
    try:
        await asyncio.to_thread(header_brand.save, data)
    except OSError:
        log.exception("could not save the header picture")
        raise web.HTTPInternalServerError(
            text="brAIn could not save that; the add-on log says why.")
    return web.json_response(header_brand.payload(settings_store.load()))


async def h_header_logo_delete(request: web.Request) -> web.Response:
    await asyncio.to_thread(header_brand.remove)
    return web.json_response(header_brand.payload(settings_store.load()))


def _voice_settled(old: str) -> int:
    """In the step that stores a new voice, a line of brAIn's instruction
    overrides or its persona that still names another voice becomes one
    yes/no question per file, whose Yes makes the edit (`self_care.
    voice_questions`, #769). Not an unattended write: those files are
    words a person wrote. How many were filed."""
    voice = personality.identity().get("voice") or ""
    if not voice or voice.lower() == str(old or "").lower():
        return 0
    filed = 0
    try:
        for row in self_care.voice_questions(voice, old):
            if findings_store.add_case(row):
                filed += 1
    except Exception as exc:  # noqa: BLE001 — never the save it followed
        log.warning("could not read brAIn's files for the old voice: %s", exc)
    return filed


# A file the chat cannot write is never the person's problem to fix.
CHAT_IDENTITY += "\n\n" + ownership.AGENT_RULE


def routes(app: web.Application) -> None:
    app.router.add_get("/api/features", h_features_get)
    app.router.add_put("/api/features", h_features_put)
    app.router.add_get("/api/morph/state", h_morph_state)
    app.router.add_post("/api/morph/request", h_morph_request)
    app.router.add_get("/api/minecraft", h_minecraft_get)
    app.router.add_put("/api/minecraft", h_minecraft_put)
    app.router.add_post("/api/minecraft/undo", h_minecraft_undo)
    app.router.add_get("/api/personality", h_personality_get)
    app.router.add_put("/api/personality", h_personality_put)
    app.router.add_get("/header-logo", h_header_logo_get)
    app.router.add_put("/api/header/logo", h_header_logo_put)
    app.router.add_delete("/api/header/logo", h_header_logo_delete)
