"""What nearly every area uses: starting a Claude run, the house's clock, request bodies, the memory inbox."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

from aiohttp import web

import addon_options
import asleep
import baselines
import brief
import engine
import facts_store
import findings_store
import notify_kinds
import notify_router
import numfmt
import ownership
import rhythm
import run_queue
import settings_store
import usage_store
from categories import CLOCK_LINES

from areas.options import (
    MAX_MEMORY_CHARS, MEMORY_INBOX_DIR, PERSON_ACT_TIMEOUT_S, PERSON_ONLY,
    SHARED_MEMORY_FILE, eff_model, person_acts,
)

log = logging.getLogger("brain")


def person_only(request: web.Request, said: str = PERSON_ONLY) -> None:
    """Refuse a route that is a person's to press to anything but the page.

    The page comes through Home Assistant's ingress, where somebody is
    signed in. A hook, a script, brAIn's own tools and any command a session
    runs reach the same port from inside the add-on, and are nobody
    (`ownership.from_ingress`). ``said`` is the sentence they are told.
    """
    if not ownership.from_ingress(request):
        raise web.HTTPForbidden(text=said)


async def _person_run(prompt: str, read_system: str, act_system: str,
                      timeout: int, max_turns: int, source: str,
                      **kwargs) -> dict:
    """Run a person's question read-only, or — with the switch on — with
    the chat's reach on the chat's channel, so the action gate's switch path,
    the protected list, house rules and the tripwire are what stand in front
    of it, exactly as they do in the chat."""
    if person_acts():
        return await _claude(
            engine.run_agent, prompt, act_system, eff_model(),
            max(timeout, PERSON_ACT_TIMEOUT_S), max_turns, source,
            env={"BRAIN_CHANNEL": "chat"}, **kwargs)
    return await _claude(engine.run_analyst, prompt, read_system, eff_model(),
                         timeout, max_turns, source, **kwargs)


# ---------------------------------------------------------------------------
# Memory hand-off (brain integration, /share inbox fallback)
# ---------------------------------------------------------------------------

async def _call_ha_service(service: str, data: dict) -> bool:
    """Call a brain.<service> HA service; False when it isn't there.

    The integration ships with the brAIn add-on and may simply not
    be installed — every failure here is expected and non-fatal.
    """
    try:
        import ha_data  # deferred so the module loads without aiohttp in tests
        await ha_data.call_service(service, data)
        return True
    except Exception as exc:  # noqa: BLE001 — best-effort hand-off
        log.debug("brain.%s unavailable: %s", service, exc)
        return False


async def _submit_memory(fact: str, source: str = "insights", **about) -> None:
    """Queue a fact off the loop. ``about`` is `_queue_memory_fact`'s
    keywords — the subject a writer knows, the run that taught it."""
    await asyncio.to_thread(
        lambda: _queue_memory_fact(fact, source, **about))


# ---------------------------------------------------------------------------
# Generation worker
# ---------------------------------------------------------------------------

def _tok(n: int) -> str:
    """A token count as a person would say it: 41231 -> "41.2k"."""
    return f"{n / 1000:.1f}k" if n >= 1000 else str(int(n))


# The engine's three runners. A run made through `_claude` with one of these
# is told whether a person asked for it, which is the one thing that lets a
# typed model reach a job a timer may not run on it (`model_plan`).
def _engine_runners() -> tuple:
    return (engine.run_claude, engine.run_analyst, engine.run_agent)


async def _claude(fn, *args, priority: int = run_queue.SCHEDULED, **kwargs):
    """Run one engine call on the Claude run queue, in its turn.

    Every `engine.run_*` the server makes goes through here rather than
    `asyncio.to_thread`: the default thread pool is where every store read
    runs, and minutes-long Claude processes sharing it with them — fourteen
    call sites, no limit and no order — is what let a Done pressed in Home
    Assistant wait behind two investigations and a Reply. See `run_queue`.
    `priority` is SAFETY, PRESS or SCHEDULED; a press is also `pressed`
    to the engine.
    """
    if fn in _engine_runners() and "pressed" not in kwargs:
        kwargs["pressed"] = priority == run_queue.PRESS
    return await run_queue.run(fn, *args, priority=priority, **kwargs)


def _record_usage(result: dict, insight_id: str) -> dict:
    """Book a finished Claude invocation's tokens against the session budget,
    and say out loud what it cost.

    Every Claude run the panel makes lands here, which is why the log line
    lives here rather than in each of the three callers. The add-on used to
    log the size of the data it collected and then never mention the price
    of the run it spent that data on — so the only visible evidence a card
    was expensive was the usage pill moving, after the fact, with nothing
    on screen attributing it. Best-effort throughout: usage accounting must
    never break the run it is accounting for.
    """
    try:
        cost = usage_store.split_from_meta(result.get("meta") or {})
        usage_store.record_run(cost["total"], insight_id)
        if cost["total"]:
            log.info("%s cost %s tokens (%s in + %s out; %s read from cache, free) "
                     "— 5-hour window now %s", insight_id, _tok(cost["total"]),
                     _tok(cost["input"]), _tok(cost["output"]), _tok(cost["cached"]),
                     _tok(usage_store.window_tokens()))
        return cost
    except Exception as exc:  # noqa: BLE001
        log.debug("usage recording failed: %s", exc)
        return usage_store.split_from_meta({})


def _clean_entity_ids(value, max_items: int) -> list[str]:
    """A model-returned list of entity ids: real ids only, deduped, capped.

    `ha_data.is_entity_id` is the authority rather than a pattern written
    again here — the same reason `history_params` drops an id that is not
    one instead of escaping it. An id that is not an id names nothing, so
    keeping it would only cost a lookup on a made-up string.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        item = item.strip()
        if ha_data.is_entity_id(item) and item not in out:
            out.append(item)
        if len(out) >= max_items:
            break
    return out


def _clean_strings(value, max_items: int, max_chars: int) -> list[str]:
    """Sanitize a model-returned string array: strings only, trimmed, capped."""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        item = item.strip()
        if item:
            out.append(item[:max_chars])
        if len(out) >= max_items:
            break
    return out


def _findings_notify_target() -> tuple[str, str]:
    """Where new findings should be pushed, and from what severity up.

    The add-on option is the source of truth (live via the options poller,
    so a Configuration-tab edit lands without a restart); the environment
    variables are the fallback run.sh exports for the same options, which is
    what keeps this working when the Supervisor is unreachable.

    A third source sits under both: what somebody chose in onboarding's
    first step while the Supervisor would not take it. It is read LAST of
    the three, so a Configuration-tab entry always wins the moment there
    is one.

    The environment is the option as it stood at boot, so it is read only
    while the live options are not known: read under an option that has
    since been emptied, it kept notifying the phone somebody had just
    switched off in ⚙ until the next restart.
    """
    known = addon_options.snapshot()
    opts = known or {}
    service = str((opts.get("findings_notify_service") if known is not None
                   else os.environ.get("BRAIN_FINDINGS_NOTIFY", ""))
                  or settings_store.load().get("findings_notify_service")
                  or "").strip()
    severity = str(opts.get("findings_notify_min_severity")
                   or os.environ.get("BRAIN_FINDINGS_NOTIFY_MIN_SEVERITY",
                                     "")).strip().lower()
    if severity not in findings_store.SEVERITIES:
        severity = notify_router.DEFAULT_MIN_SEVERITY
    # A level pressed on ⚙ › Notifications (#1598) is the newest word on
    # what may ring a phone, so it is read over the option. Unset — every
    # install that never pressed one — the option decides, as before; a
    # settings file that cannot be read changes nothing.
    try:
        chosen = settings_store.load().get("notify_level")
    except Exception:  # noqa: BLE001 — the floor never fails on this
        chosen = ""
    if isinstance(chosen, str) and chosen in findings_store.SEVERITIES:
        severity = chosen
    return service, severity


def _notify_route(kind: str = "info") -> notify_kinds.Route:
    """The phones, the sound and the hours a kind of message has in the
    table in ⚙ › Notifications. With nothing set there, the one phone."""
    return notify_kinds.route(
        settings_store.load().get(notify_kinds.SETTING) or {}, kind,
        _findings_notify_target()[0])


def _quiet_hours(kind: str = "") -> tuple[int | None, int | None]:
    """The hours between which only an urgent finding may ring a phone: the
    house's, or those a kind of message has of its own."""
    opts = addon_options.snapshot() or {}
    stored = settings_store.load()
    own = _notify_route(kind).quiet if kind else None
    if own is not None:
        return own

    def _hours(key: str, env: str):
        # The panel's own copy is the last resort — see
        # `_findings_notify_target` for why there is one at all.
        if opts.get(key) is not None:
            return notify_router.parse_hour(opts[key])
        hour = notify_router.parse_hour(os.environ.get(env, ""))
        return hour if hour is not None \
            else notify_router.parse_hour(stored.get(key) or "")

    return _hours("notify_quiet_start", "BRAIN_NOTIFY_QUIET_START"), \
        _hours("notify_quiet_end", "BRAIN_NOTIFY_QUIET_END")


# Tonight, as the alarm tells it (`asleep.follow`): in memory, so a restart
# in the night reads it off the panel again.
_TONIGHT: dict = {"night": {}}


def _night(now: float) -> dict:
    """`asleep.follow` for this house, off the states the bus keeps."""
    tz, _name = baselines.house_timezone()
    _TONIGHT["night"] = night = asleep.follow(
        _TONIGHT["night"], findings_store.LIVE_STATES, now, tz)
    return night


def _house_asleep(now: float) -> dict:
    """Whether the house is asleep, since when and from what
    (`asleep.read`); ``up_at`` is when the alarm said this morning that
    somebody got up, and ``night`` which night this is. A caller with hours
    of its own adds this to them only while ``source`` is ``alarm``."""
    night = _night(now)
    tz, _name = baselines.house_timezone()
    profile = None if asleep.by_alarm(night) else rhythm.profile()
    return {**asleep.read(night, now, tz, profile),
            "up_at": night.get("up_at"), "night": night.get("night")}


def _quiet_now(now: float, kind: str = "") -> str:
    """Why only an urgent notice may ring now, or "": inside the quiet
    hours (a kind of message may have its own), or the alarm says the house
    is asleep already, or still. The alarm only adds to the hours: a
    household that set none asked to be told at any hour, and is."""
    start, end = _quiet_hours(kind)
    if start is None or end is None or start == end:
        return ""
    tz, _name = baselines.house_timezone()
    if notify_router.in_quiet_hours(now, start, end, tz):
        return (f"it is inside your quiet hours ({numfmt.house_clock(start, 0)}"
                f"–{numfmt.house_clock(end, 0)})")
    house = _house_asleep(now)
    return house["why"] if house["source"] == "alarm" else ""


def _local_now(now: float):
    """`now` on the house's own clock. One implementation, one answer."""
    import datetime  # noqa: PLC0415 — the module has no other need of it

    tz, _name = baselines.house_timezone()
    return datetime.datetime.fromtimestamp(now, tz)


def _now_line(now: float) -> str:
    """The house's clock as a model reads it: weekday, date, time, zone.

    A prompt full of "3 h ago" says nothing about whether it is three in
    the afternoon or three in the morning, and that is most of what makes
    a door opening worth a look.
    """
    local = _local_now(now)
    _tz, name = baselines.house_timezone()
    # In the house's own clock, with the rule for every time the run
    # writes: a run handed "23:05" in a 12-hour house wrote one finding in
    # both clocks (#2497).
    style = numfmt.house_clock_style()
    said = (f"{local:%A} {local.day} {local:%B %Y}, "
            f"{numfmt.clock_time(local.hour, local.minute, style or '24h')}"
            f" ({name})")
    rule = CLOCK_LINES.get(style)
    if not rule:
        return said
    return (f"{said}. {rule} A time on another day says which day "
            f"(\"Mon {numfmt.clock_time(18, 42, style)}\").")


def _house_clock(ts: float, style: str | None = None) -> str:
    """A time on the house's clock, in the house's style: "11:20 PM", and
    "Tue 9:00 AM" when it is not today (a weekly limit's reset): the one
    rule every card and finding says a moment by (`numfmt.moment`)."""
    tz, _name = baselines.house_timezone()
    return numfmt.moment(ts, tz, style=style or _clock_style())


def _clock_at(ts: float) -> str:
    """A moment's time of day in the house's zone and clock (#2282)."""
    local = _local_now(ts)
    return numfmt.house_clock(local.hour, local.minute)


def _clock_style() -> str:
    """'12h' or '24h': the house's country off Core's config, else its
    timezone. Best effort — an unreadable config is the zone's answer."""
    country = ""
    try:
        with open("/config/.storage/core.config", encoding="utf-8") as fh:
            country = str((json.load(fh).get("data") or {}).get("country")
                          or "")
    except (OSError, ValueError, TypeError, AttributeError):
        # No config to read (a dev checkout, an older Core with no
        # country): the zone decides, which is the documented fallback.
        pass
    try:
        _tz, name = baselines.house_timezone()
    except Exception:  # noqa: BLE001 — no zone is no zone's answer
        name = ""
    return brief.clock_style(country, name)


READ_ONLY_TOOLS = (
    "You have Home Assistant's reading tools; you can change nothing. "
    "Read the current state and the history of what they asked about "
    "before you answer. If they ask for a change — an automation, a "
    "Lovelace dashboard, anything in the house — say brAIn makes it in the "
    "brAIn chat, or here once \"Let brAIn act without asking\" is on; "
    "never say it cannot be done.")


# ---------------------------------------------------------------------------
# The panel's own loops, and whether each is still going
# ---------------------------------------------------------------------------
# Every long-lived task the panel starts is created through `_supervise`,
# which hangs a done-callback on it: a loop that raised, or returned, is a
# loop that has stopped for good, and the only trace it used to leave was
# an unretrieved-exception line at some later garbage collection — while
# `/api/status` went on saying "queued" about cards nothing would ever
# generate and the health verdict said ok. The worker and the loops that
# beat (`_beat`) also say when they last went round, so one that is alive
# and stuck is told apart from one that is fine. Read by
# `_loop_health` into `/api/diagnostics`, where `health.problems` turns a
# dead or stalled one into a state and a sentence.
LOOPS: dict[str, dict] = {}


def _beat(name: str) -> None:
    """A supervised loop went round. Cheap on purpose: one dict write."""
    row = LOOPS.get(name)
    if row is not None:
        row["beat_at"] = time.time()


# ---------------------------------------------------------------------------
# HTTP handlers
# ---------------------------------------------------------------------------

def _read_json(path: Path) -> dict | None:
    """One stored JSON object, or None for "there is nothing readable here".

    A file that is missing and one that is half-written are the same answer
    to every caller here — a 404 — and both are what the handlers already
    did with `except (OSError, ValueError)`. It is a named function so the
    read can be handed whole to `asyncio.to_thread`: `open` and `json.loads`
    are the blocking halves, and splitting them across the loop would put
    one of them back on it.
    """
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


# The registry the facts tagger reads: the entity ids and area names the
# last checks pass saw. Refreshed from the snapshot that pass already
# fetched, never fetched for the tagger's own sake — it runs on the
# minute over every queued line, and a registry read per minute is a
# request nobody asked for.
_FACTS_CTX: dict = {"entities": frozenset(), "areas": {},
                    "entity_areas": {}, "area_aliases": {}, "devices": {},
                    "entries": {}, "self_entities": frozenset(), "at": 0.0}

# What every entity the last checks pass saw is CALLED, and where it is:
# `{entity_id: {"name": ..., "area": ...}}`. The feed reads it so a card
# says "Laundry Room Countertop" rather than `light.laundry_room_countertop`
# — a check's own sentence already uses the friendly name, but a Resident
# claim, a fix and every evidence row name the id, and an id is a thing a
# person has to translate before they can read the card. Refreshed from
# the snapshot that pass already fetched, `_FACTS_CTX`'s rule: never a
# registry read for the feed's own sake.
_NAMES: dict[str, dict] = {}
# Each lock's own door sensor and its door's dedicated contact sensor, off
# the last checks pass's registries (`closures.door_pairs`, #1130): the
# readers that say whether a door is open now ask `closures.outvoted` with
# it and the live states, so the house summary, the brief and Morph agree
# with the bedtime check about a door the lock's sensor misreads.
_DOOR_PAIRS: dict[str, dict] = {}
# Entity ids in prose. The same shape `ha_data.ENTITY_ID_RE` accepts,
# bounded so `e.g.` and a version number do not read as one.
_ENTITY_IN_TEXT_RE = re.compile(r"\b([a-z_]+)\.([a-z0-9_]+)\b")


def _device_class(eid: str) -> str:
    """What kind of thing an entity is, by the registry's word (`_NAMES`),
    or "" where nothing says."""
    return str((_NAMES.get(str(eid or "")) or {}).get("class") or "")


async def _json_body(request: web.Request) -> dict:
    """The request body as a dict, or {} — never a crash.

    A JSON array or string parses fine and is truthy, so the old
    `(body or {}).get(...)` raised AttributeError on it — malformed client
    input surfacing as an unhandled 500 instead of being ignored like an
    absent body.
    """
    if not request.can_read_body:
        return {}
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


# -- knowledge (the analyst's viewable memory) ------------------------------

def _read_shared_memory() -> str:
    try:
        return SHARED_MEMORY_FILE.read_text(
            encoding="utf-8", errors="replace")[:MAX_MEMORY_CHARS]
    except OSError:
        return ""


def _queue_memory_fact(fact: str, source: str = "panel",
                      confidence: str = "medium", *, subject: str = "",
                      subjects=(), run_id: str = "",
                      expires: str = "", record: bool = False,
                      settles: str = "", said_words: str = "",
                      asked: str = "") -> None:
    """Append a candidate fact to the memory inbox.

    The panel does NOT write memory.md. One writer owns that document —
    the consolidator — which is what lets the terminal, voice, insights,
    and study sessions all feed the same memory without a lock between
    them. Everything here is a queue.

    ``subject``/``subjects`` are what the writer KNOWS the fact is about —
    the finding's entity, a case's evidence, the device a curiosity run
    asked about. Without them the facts store could only tag a line by
    finding a literal entity id or a room's name in it, and a sentence
    written for a person carries neither: a correction about "the porch
    sensor" landed as a fact about the whole house, which the next look
    at that sensor may never be shown. ``run_id`` is the conversation
    that taught it, which is what the Knowledge tab's "See the run" opens.
    ``settles`` is the guess this line answers, as it was asked, for the
    consolidator to take a line saying it is unconfirmed out by.
    ``said_words`` is what a person typed when ``fact`` is the sentence made
    of it (`fact_words.taught`), which Knowledge shows as its source, and
    ``asked`` the question or report of brAIn's it was typed under.
    Absent keys are not written, so a line from a writer that knows none
    of this is the line it always was.
    """
    is_record = record is True
    try:
        MEMORY_INBOX_DIR.mkdir(parents=True, exist_ok=True)
        record = {"ts": int(time.time()), "source": source, "fact": fact,
                  "confidence": confidence}
        named = [str(s).strip() for s in ([subject] + list(subjects or ()))
                 if str(s or "").strip()]
        named = list(dict.fromkeys(named))
        if named:
            record["subject"] = named[0]
            if len(named) > 1:
                record["subjects"] = named[1:facts_store.MAX_SUBJECTS]
        if run_id:
            record["run_id"] = str(run_id)[:64]
        if expires:
            record["expires"] = str(expires)[:10]
        if is_record:
            # The record of something done, not a fact about the house
            # (`facts_store.is_record`).
            record["record"] = True
        for key, value in (("settles", settles), ("said_words", said_words),
                           ("asked", asked)):
            if value:
                record[key] = str(value)[:facts_store.MAX_TEXT]
        line = json.dumps(record, ensure_ascii=False)
        path = MEMORY_INBOX_DIR / f"{int(time.time())}-{source}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError as exc:
        # A failed hand-off must never break an insight run.
        log.debug("memory inbox write failed: %s", exc)


def _refusal(exc: Exception) -> str:
    """An exception message fit for an HTTP reason line.

    A session error can carry a stderr tail, and a reason is a status-line
    fragment: aiohttp (rightly) refuses newlines in one, so passing the
    message through unwhitened turned "the session died" into a 500 about
    carriage returns. One line, bounded, or the refusal cannot be sent.
    """
    return " ".join(_exc_text(exc).split())[:300] or "refused"


def _exc_text(exc: BaseException) -> str:
    """What `str(exc)` says, read off the exception's own fields.

    A refusal's sentence is the answer a person sent a value for ("the
    schedule needs a time"), so the panel hands it back. Building it from
    `args` / `strerror` rather than `str()` keeps the same words while
    saying, in a form a scanner can follow, that it is the message and
    never a traceback. An exception that keeps its message somewhere else
    answers with its type name rather than an empty sentence.
    """
    if isinstance(exc, OSError) and exc.strerror:
        text = (f"[Errno {exc.errno}] {exc.strerror}"
                if exc.errno is not None else str(exc.strerror))
        if exc.filename is not None:
            text += f": {exc.filename!r}"
            if exc.filename2 is not None:
                text += f" -> {exc.filename2!r}"
        return text
    args = exc.args
    if len(args) == 1:
        text = str(args[0])
    elif args:
        text = str(args)
    else:
        text = ""
    return text or type(exc).__name__
