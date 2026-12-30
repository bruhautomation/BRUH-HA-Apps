"""Who or what changed something — the action miner.

A state carries no cause. ``light.kitchen`` is on; nothing in the state
machine says whether a person pressed a switch, an automation fired, a
voice command asked, or brAIn did it. The one place Home Assistant records
that is the **logbook**, which walks each event's context chain back to
whatever started it, and this module reads the logbook and files every
change under a cause.

Four things are worth knowing before changing anything here.

**Proximate cause and root cause are different, and both are recorded.**
An automation a person started from the UI carries *both* a
``context_entity_id`` (the automation) and a ``context_user_id`` (the
person). The automation is what changed the light; the person is why the
automation ran. Reporting only the user turns every automation into "you
did this", and reporting only the automation loses the one fact that
explains an unexpected run. ``cause``/``by`` are the proximate half and
``root_user`` is the other.

**brAIn's own actions are recorded, not inferred.** Nothing in a context
says "brAIn": the MCP server calls Core over the REST API with the
Supervisor's token, exactly like every other add-on, so a change brAIn
made is indistinguishable from one any integration made. So the MCP
server appends every service call it makes to a ledger
(``/config/.brain/actions.jsonl``) and this module joins the logbook
against it. Knowing what we did because we wrote it down is the only
honest version of this; guessing it from a token that a dozen other
things share is not.

**A change with no context at all is ``unattributed``, and that is a
finding-shaped answer, not a failure.** A physical press on a wall switch
and a push from a device's integration reach Home Assistant the same way.
Calling either one is a guess, and a timeline that guesses is a timeline
nobody can use as evidence.

**Nothing here is persisted.** Every question this answers is a question
about a window — a day for the timeline, a day for the override check —
so every function is pure over one fetch. A store would buy longer
windows at the cost of a second thing to keep true.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import logging
import os
import re
from typing import Any

log = logging.getLogger("brain.actions")

LEDGER_FILE = os.environ.get("BRAIN_ACTION_LEDGER",
                             "/config/.brain/actions.jsonl")
# How long after brAIn asked for something the resulting state change may
# arrive and still be attributed to it. A service call is synchronous but
# the state it produces is not: a bulb answers in well under a second, a
# thermostat can take several.
BRAIN_MATCH_S = 20.0
# A person putting something back within this long after an automation
# moved it is undoing the automation, not making an unrelated decision.
OVERRIDE_WINDOW_S = 900.0
# Above this many entries one fetch is not a window any more. Mining stops
# and says so rather than parsing an unbounded list.
MAX_ENTRIES = 40_000

# The fixed vocabulary. A cause outside this set is a bug, not a new kind
# of cause: every reader (the check, the tab's filter, the MCP tool)
# switches on it.
CAUSES = (
    "brain",          # brAIn, matched against its own ledger
    "automation",
    "script",
    "scene",
    "voice",          # a conversation agent — Assist, or another one
    "person",         # a signed-in user, with no automation above them
    "app_account",    # an app's own account, which nobody signs in to
    "unattributed",   # a wall switch, or a device's integration; unknowable
)
# Home Assistant's own entity-id shape. This is a *barrier*, not a
# nicety: an entity id arrives from a URL path and is put into the query
# of a request this process then makes to Core, so anything unvalidated
# there is somebody else choosing what brAIn asks Core for. Quoting alone
# would stop the `&` and keep the rest; refusing anything that is not an
# entity id is the answer to a question that has exactly one legal shape.
ENTITY_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def is_entity_id(value: str) -> bool:
    return bool(ENTITY_RE.match(str(value or "")))


# The domains of a context_entity_id that name what ran, in the order they
# are tested. A scene called by a script is reported as the script: the
# outer thing is the one somebody would go and edit.
CONTEXT_DOMAINS = ("automation", "script", "scene")
# The events that say one of them RAN, as opposed to a person calling it.
RUN_EVENTS = ("automation_triggered", "script_started")
# The integrations through which a cloud speaker passes on what somebody
# said to it. Home Assistant Cloud calls as a user of its own, so without
# these a command spoken to one would read as an app's.
RELAYS = ("google_assistant", "alexa")


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------

def parse_when(value: Any) -> float | None:
    """A logbook ``when`` as epoch seconds, in both shapes it comes in.

    The REST endpoint formats it as an ISO string and the WebSocket event
    stream as a float, from the same processor — so anything that reads
    one and not the other works until somebody points it at the other
    transport.
    """
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str) or not value:
        return None
    try:
        when = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.timestamp()


def domain_of(entity_id: str) -> str:
    return str(entity_id or "").split(".", 1)[0]


# ---------------------------------------------------------------------------
# brAIn's own ledger
# ---------------------------------------------------------------------------

def read_ledger(since: float, path: str | None = None) -> list[dict]:
    """brAIn's own service calls since ``since``.

    The writer is ``ha_mcp_server.record_action``, a different process
    running as a different user, and what both know of the file is
    ``scripts/brain_ledger.py``.

    A missing file means brAIn has not acted, which is the same answer as
    an empty one. Each call carries how it ended (`outcome`, `why`,
    `changed`) where that was written down.
    """
    out: list[dict] = []
    for row in ledger_file().read(path or LEDGER_FILE):
        ts = parse_when(row.get("ts"))
        if ts is not None and ts >= since:
            row["ts"] = ts
            out.append(row)
    return out


def ledger_file():
    """`scripts/brain_ledger.py`, beside the panel in the image as in the
    repo: the one reader and writer of the ledger's file."""
    import sys  # noqa: PLC0415

    scripts = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)
    import brain_ledger  # noqa: PLC0415
    return brain_ledger


def changed_nothing(call: dict) -> bool:
    """Whether a call left the house as it was: Home Assistant refused it
    and it was about one thing at most. One about several (a room, a list,
    a scene) may have moved some of them before it failed."""
    named = call.get("entities") or ()
    return (call.get("outcome") == "failed" and len(named) <= 1
            and not call.get("target")
            and not any(domain_of(e) in CONTEXT_DOMAINS for e in named))


def _ledger_index(calls: list[dict]) -> dict[str, list[tuple[float, str]]]:
    """{entity_id: [(call time, channel), ...]} for the entities brAIn named.

    An area or device target is deliberately not resolved: the MCP server
    records what it was asked for, and resolving a target here would need
    the registries at the time of the call rather than now. What such a
    call changed is `_reached`'s to say, and only of an app's change.
    A call that changed nothing explains nothing.

    The channel is whatever the row says asked (``voice``, ``chat``,
    ``terminal``, an unattended job's name) and ``""`` for a row written
    before rows said, which reads as brAIn acting on its own — the answer
    every row got before.
    """
    index: dict[str, list[tuple[float, str]]] = {}
    for call in calls:
        if changed_nothing(call):
            continue
        channel = str(call.get("channel") or "")
        for eid in call.get("entities") or []:
            if isinstance(eid, str) and eid:
                index.setdefault(eid, []).append((call["ts"], channel))
    for times in index.values():
        times.sort()
    return index


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

# The channels a PERSON drives. A change brAIn made because somebody said
# "turn the hall light back on" to a brAIn voice agent, or typed it into the
# chat or the terminal, is that person's change — and filing it as brAIn's
# own automated move made a spoken correction of a motion rule read as
# "'Hall motion' and 'brAIn' keep undoing each other", and kept it out of
# the overrides and the habits, which all look for a person.
# Every other channel — a card, a fix, the Resident, the automation
# listener, a row from before rows said — stays `brain`: an unattended run
# filed as a person would invent the overrides and habits it then reports.
PERSON_CHANNELS = {
    "voice": ("voice", "you, through a brAIn voice assistant"),
    "chat": ("person", "you, in the brAIn chat"),
    "terminal": ("person", "you, in the brAIn terminal"),
    # Claude (claude.ai, Claude Duet, Claude Desktop) through brAIn's own
    # MCP server: an administrator signed in, asking in their own words.
    "connector": ("person", "you, in Claude through brAIn's connector"),
}


def _brain_call(index: dict[str, list], entity_id: str,
                ts: float) -> str | None:
    """The channel of the brAIn call that explains this change, or None.

    The NEAREST call before the change wins, so a person's voice command a
    second before the change is not credited to an unattended run that
    touched the same light nineteen seconds earlier.
    """
    found = None
    for entry in index.get(entity_id, ()):
        called, channel = entry if isinstance(entry, tuple) else (entry, "")
        if called <= ts <= called + BRAIN_MATCH_S:
            found = channel
    return found


def _reached(calls: list[dict], entry: dict, ts: float) -> str | None:
    """The channel of the brAIn call an APP's change came out of without
    being named in it (a room, a scene, a group), or None.

    Asked only of a change made by one of Home Assistant's own app users:
    brAIn calls as one, so a person's change can never be claimed here, and
    the one thing left to tell apart is another app. Either Home Assistant's
    answer to the call listed the entity (or the call named it, and was said
    to have failed), or the change came out of the same service brAIn had
    just aimed at more than it named."""
    entity_id = str(entry.get("entity_id") or "")
    asked = (entry.get("context_domain"), entry.get("context_service"))
    first = bisect.bisect_left(calls, ts - BRAIN_MATCH_S, key=_called)
    last = bisect.bisect_right(calls, ts, key=_called)
    for call in reversed(calls[first:last]):
        wide = call.get("target") or call.get("domain") in CONTEXT_DOMAINS
        if (entity_id in (call.get("changed") or ())
                or entity_id in (call.get("entities") or ())
                or (wide and asked == (call.get("domain"),
                                       call.get("service")))):
            return str(call.get("channel") or "")
    return None


def _called(call: dict) -> float:
    return call["ts"]


def classify(entry: dict, users: dict[str, dict] | None = None,
             brain_index: dict[str, list[float]] | None = None,
             brain_calls: list[dict] | None = None) -> dict:
    """One logbook entry's cause, as ``cause``/``by``/``by_name`` plus the
    root user behind it.

    Home Assistant has already walked the context chain by the time an
    entry reaches here — ``context_entity_id`` names what ran and
    ``context_user_id`` names who started it. What is left is deciding
    which of the two is the answer, and that is the proximate/root split
    in this module's docstring.

    ``users`` is `household_users`': an account an integration made for an app
    (``made``, a wall screen's) is not a person either, and what came through
    it is ``app_account`` under the app's name. Somebody may have pressed it
    there, so a scene or a script it called is said the way a person's is. A
    user Home Assistant itself made for an app is never a person. What one
    changed is brAIn's when a call of brAIn's
    explains it, a voice assistant's when it passed a command on, and else
    ``unattributed`` with the user's name under ``app``. ``brain_calls`` is
    the ledger, oldest first.
    """
    entity_id = str(entry.get("entity_id") or "")
    ts = parse_when(entry.get("when"))
    user_id = str(entry.get("context_user_id") or "")
    user = (users or {}).get(user_id) or {}
    app = str(user.get("name") or "an app") if user.get("app") else ""
    made = str(user.get("name") or "an app") if user.get("made") else ""
    person = bool(user_id) and not app
    user_name = str(user.get("name") or "")
    out = {
        "cause": "unattributed",
        "by": "",
        "by_name": "",
        "root_user": user_id if person else "",
        "root_user_name": user_name if person else "",
    }
    if app or made:
        out["app"] = app or made

    channel = (_brain_call(brain_index, entity_id, ts)
               if brain_index and ts is not None else None)
    ctx_entity = str(entry.get("context_entity_id") or "")
    ctx_domain = str(entry.get("context_domain") or "")
    if (channel is None and app and brain_calls and ts is not None
            and domain_of(ctx_entity) not in ("automation", "script")):
        channel = _reached(brain_calls, entry, ts)
    if channel is not None:
        if channel in PERSON_CHANNELS:
            out["cause"], out["by_name"] = PERSON_CHANNELS[channel]
            out["via"] = "brain"
            return out
        out["cause"] = "brain"
        out["by_name"] = "brAIn"
        return out

    # The context entity is the authority when it is one of the three
    # domains that *run* something; context_domain alone is not, because
    # a `light.turn_on` service call sets it to "light". A person pressing
    # a scene or a script sets it to that: the domain of what they called,
    # not a thing that ran by itself, and the change is theirs. A scene
    # never runs by itself, so with a person behind it it is always theirs.
    ctx_kind = domain_of(ctx_entity) if ctx_entity else ""
    pressed = ""
    if ctx_kind not in CONTEXT_DOMAINS and ctx_domain in CONTEXT_DOMAINS:
        ctx_kind = ctx_domain
        if person and entry.get("context_event_type") not in RUN_EVENTS:
            pressed = ctx_domain
    elif ctx_kind == "scene" and person:
        pressed = ctx_kind
    if ctx_kind in CONTEXT_DOMAINS and ctx_entity != entity_id \
            and not pressed:
        out["cause"] = ctx_kind
        out["by"] = ctx_entity
        out["by_name"] = str(entry.get("context_entity_id_name")
                             or entry.get("context_name") or ctx_entity)
        return out

    if ctx_domain == "conversation" or (app and ctx_domain in RELAYS):
        out["cause"] = "voice"
        out["by_name"] = str(entry.get("context_name") or "a voice assistant")
        return out

    if person:
        out["cause"] = "app_account" if made else "person"
        out["by"] = user_id
        out["by_name"] = made or user_name or "someone signed in"
        if pressed and domain_of(entity_id) != pressed:
            out["via"] = pressed
    return out


# ---------------------------------------------------------------------------
# Mining
# ---------------------------------------------------------------------------

def mine(entries: list[dict], users: dict[str, dict] | None = None,
         brain_calls: list[dict] | None = None,
         cap: int = MAX_ENTRIES) -> dict:
    """Logbook entries as attributed actions, oldest first.

    Entries with no ``entity_id`` are dropped — a logbook line about an
    automation triggering is the *cause* of the changes around it, and
    keeping it too would report every automation run twice.
    """
    brain_calls = sorted(brain_calls or [], key=_called)
    brain_index = _ledger_index(brain_calls)
    actions: list[dict] = []
    capped = False
    scripts = _script_starts(entries)
    for i, entry in enumerate(entries or []):
        if i >= cap:
            capped = True
            break
        if not isinstance(entry, dict):
            continue
        entity_id = str(entry.get("entity_id") or "")
        state = entry.get("state")
        if not entity_id or state is None:
            continue
        ts = parse_when(entry.get("when"))
        if ts is None:
            continue
        action = {
            "ts": ts,
            "entity_id": entity_id,
            "name": str(entry.get("name") or entity_id),
            "state": str(state),
        }
        action.update(classify(entry, users, brain_index, brain_calls))
        if action["cause"] == "app_account":
            ran = _called_with(entry, ts, scripts)
            if ran:
                action["by_name"] += f", with {ran}"
        actions.append(action)
    actions.sort(key=lambda a: a["ts"])
    _stamp_runs(actions, _run_starts(entries))
    return {"actions": actions, "capped": capped,
            "counts": count_causes(actions)}


# How long the moves of one run may be apart when the logbook did not say when
# the run started. Where it did, a run that waits and goes on is one run.
RUN_GAP_S = 30.0


# How long after a script started its last move is still said to be that
# script's, when only the account that called it ties the two together.
SCRIPT_RUN_S = 900.0
# What a script is called through when the call does not name it.
_SCRIPT_VERBS = frozenset({"turn_on", "toggle", "turn_off", "reload"})


def _script_starts(entries: list[dict]) -> list[tuple]:
    """``(when, user, entity id, name)`` for each script Core logged as
    started, oldest first."""
    out = []
    for entry in entries or ():
        if (isinstance(entry, dict) and entry.get("state") is None
                and entry.get("domain") == "script" and entry.get("entity_id")):
            ts = parse_when(entry.get("when"))
            if ts is not None:
                eid = str(entry["entity_id"])
                out.append((ts, str(entry.get("context_user_id") or ""), eid,
                            str(entry.get("name") or eid)))
    return sorted(out)


def _called_with(entry: dict, ts: float, scripts: list[tuple]) -> str:
    """The name of the scene or script an app's account called to make this
    change, or "": the one the logbook names, else the only script that
    account started shortly before."""
    domain = str(entry.get("context_domain") or "")
    if domain_of(entry.get("context_entity_id")) == "scene":
        return str(entry.get("context_entity_id_name") or "")
    if domain != "script":
        return ""
    service = str(entry.get("context_service") or "")
    if service and service not in _SCRIPT_VERBS:
        return next((name for _ts, _who, eid, name in scripts
                     if eid == f"script.{service}"),
                    service.replace("_", " "))
    who = str(entry.get("context_user_id") or "")
    near = {name for at, user, _eid, name in scripts
            if user == who and -1.0 <= ts - at <= SCRIPT_RUN_S}
    return near.pop() if len(near) == 1 else ""


def _run_starts(entries: list[dict]) -> dict[str, list[float]]:
    """When each automation and script ran: Core's logbook has a row about
    the automation itself at every start, with no ``state`` on it."""
    starts: dict[str, list[float]] = {}
    for entry in entries or ():
        if (isinstance(entry, dict) and entry.get("state") is None
                and entry.get("domain") in ("automation", "script")
                and entry.get("entity_id")):
            ts = parse_when(entry.get("when"))
            if ts is not None:
                starts.setdefault(str(entry["entity_id"]), []).append(ts)
    return {eid: sorted(at) for eid, at in starts.items()}


def _stamp_runs(actions: list[dict], starts: dict[str, list[float]]) -> None:
    """``run`` on every move an automation or a script made: when the run
    that made it started, so nine lights one run switched are one time it
    acted. ``actions`` is oldest first."""
    last: dict[str, tuple[float, float]] = {}
    for action in actions:
        by, ts = action.get("by") or "", action["ts"]
        if action.get("cause") not in ("automation", "script") or not by:
            continue
        logged = starts.get(by) or []
        i = bisect.bisect_right(logged, ts)
        if i:
            action["run"] = logged[i - 1]
            continue
        moved, run = last.get(by, (float("-inf"), ts))
        action["run"] = run if ts - moved <= RUN_GAP_S else ts
        last[by] = (ts, action["run"])


# What Core's logbook calls its own start and stop. Both are rows with no
# ``entity_id`` (``mine`` drops them, correctly: they change no entity),
# carrying ``domain: homeassistant`` and a message of "started" or
# "stopped" — the ``EVENT_HOMEASSISTANT_START``/``STOP`` humanifiers in
# Core's logbook. "shutting down" is an older wording of the second.
LIFECYCLE_MESSAGES = {"started": "started", "stopped": "stopped",
                      "shutting down": "stopped"}


def lifecycle(entries: list[dict]) -> list[dict]:
    """Home Assistant's own starts and stops in a window, oldest first.

    The one event that explains a minute in which forty entities went
    unavailable together, and the one thing the miner deliberately does
    not keep — so it is read out of the same entries rather than fetched
    a second time.
    """
    out: list[dict] = []
    for entry in entries or []:
        if not isinstance(entry, dict) or entry.get("entity_id"):
            continue
        if str(entry.get("domain") or "") != "homeassistant":
            continue
        event = LIFECYCLE_MESSAGES.get(
            str(entry.get("message") or "").strip().lower())
        ts = parse_when(entry.get("when"))
        if event and ts is not None:
            out.append({"ts": ts, "event": event})
    out.sort(key=lambda e: e["ts"])
    return out


def ha_starts(entries: list[dict]) -> list[float]:
    """When Home Assistant itself started inside the window, oldest first.

    The starts out of `lifecycle` — the one fact that explains a row of
    devices going unavailable in the same minute.
    """
    return [e["ts"] for e in lifecycle(entries) if e["event"] == "started"]


def count_causes(actions: list[dict]) -> dict[str, int]:
    counts = {c: 0 for c in CAUSES}
    for a in actions:
        counts[a["cause"]] = counts.get(a["cause"], 0) + 1
    return counts


# ---------------------------------------------------------------------------
# What a change may be SAID to be (#2044)
# ---------------------------------------------------------------------------

# The services that can leave a thing on. An automation that only ever
# turns a light off did not switch it on, and must not excuse a light a
# wall switch left on all night.
TURNS_ON = frozenset({"turn_on", "toggle"})


def change_context(state: dict) -> dict:
    """The context of a state's last *change*, or ``{}``.

    A state carries the context of its last update, and an attribute
    update (a brightness step, a colour) replaces it without changing the
    state. So it describes the change at ``last_changed`` only when
    nothing has updated the state since; otherwise it is about something
    else and is not evidence of who switched it on."""
    if not isinstance(state, dict):
        return {}
    ctx = state.get("context")
    if not isinstance(ctx, dict):
        return {}
    changed, updated = state.get("last_changed"), state.get("last_updated")
    if updated and changed and parse_when(updated) != parse_when(changed):
        return {}
    return ctx


def set_by(action: dict) -> str:
    """What `said_cause` is asked about a mined change: its cause, or the
    scene or script a person put the thing in that state with (it was put
    there on purpose, by something that knows it is on), or the app."""
    if action.get("app") and action.get("cause") == "unattributed":
        return "app"
    via = action.get("via")
    return str(via if via in CONTEXT_DOMAINS
               else action.get("cause") or "unattributed")


def said_cause(cause: str = "", context: dict | None = None,
               apps=()) -> str:
    """Who a change may be said to be made by: ``"person"``, ``"house"``
    (an automation, a script, a scene or brAIn, or something Home
    Assistant ran) or ``""`` — not known, and then nothing may be said.

    The one rule every sentence about a change's cause follows: "by hand"
    and "no automation was involved" are claims, and they are made only on
    positive evidence of a person — a logbook cause that is one (the miner
    already put an automation above its user), or a change whose own
    context carries a user and no parent. A change with no recorded cause
    is a wall switch, a device's own integration, or an automation whose
    context Home Assistant did not keep, and nobody can tell which.
    ``context`` is `change_context`'s, never a later update's, and
    ``apps`` who the users that are apps count as (`collect`'s). A press on a
    wall screen and a page acting by itself come through the same account,
    so that one is not known."""
    cause = str(cause or "")
    if cause == "app_account":
        return ""
    if cause in PERSON_CAUSES:
        return "person"
    if cause in AUTOMATED or cause == "app":
        return "house"
    ctx = context if isinstance(context, dict) else {}
    # A parent means something ran and this change came out of it, even
    # when a user started that something: its cause is the thing that ran.
    if ctx.get("parent_id"):
        return "house"
    if ctx.get("user_id"):
        if ctx["user_id"] in apps:
            return apps[ctx["user_id"]] if isinstance(apps, dict) else "house"
        return "person"
    return ""


def switched_on_by(operated: dict, scripted: dict,
                   entity_of: dict | None = None) -> dict[str, list[dict]]:
    """``{entity_id: [{"name", "kind", "id"}]}`` — the automations and
    scripts with a step that can switch the entity on (`TURNS_ON`), read
    off `house_book.operated_by` / `scripted_by`. A step that only names
    the entity (turns it off, sets a colour) does not count. ``kind`` is
    "automation" or "script" and ``id`` its config id, so a reader can
    find its run (`last_triggered`): being able to switch a light on is
    not having done it (`brief.ran_then`).

    A device action names its entity by its registry id rather than its
    entity id; ``entity_of`` (registry id → entity id) puts it back. A
    target this cannot resolve is left out, never guessed."""
    entity_of = entity_of or {}
    out: dict[str, list[dict]] = {}
    for kind, table in (("automation", operated or {}),
                        ("script", scripted or {})):
        for key, rows in table.items():
            eid = str(key) if "." in str(key) else entity_of.get(str(key), "")
            if not eid:
                continue
            for row in rows or ():
                if not isinstance(row, dict):
                    continue
                verb = str(row.get("service") or "").rsplit(".", 1)[-1]
                name = str(row.get("alias") or "")
                if verb in TURNS_ON and name:
                    item = {"name": name, "kind": kind,
                            "id": str(row.get("id") or "")}
                    names = out.setdefault(eid, [])
                    if item not in names:
                        names.append(item)
    return out


# A look an automation or a script deliberately puts a light in (#2405):
# an armed alarm turning a lamp red, a doorbell pulsing one blue. A light
# held in it at wake-up was put there on purpose, whoever switched it on,
# and the brief must not offer it as left on. Only a COLOUR or an effect
# is a look: a plain white at full level is what any switch gives, and a
# light that happens to be in it says nothing about who put it there.
_COLOUR_KEYS = ("rgb_color", "rgbw_color", "rgbww_color", "hs_color",
                "xy_color", "color_name")
_LOOK_KEYS = _COLOUR_KEYS + ("effect", "brightness", "brightness_pct",
                             "brightness_step", "brightness_step_pct")
# The colour names an automation is written with, as Home Assistant reads
# them (CSS). A name not here is not matched: the look is not identified,
# never guessed.
_NAMED_RGB = {
    "red": (255, 0, 0), "green": (0, 128, 0), "lime": (0, 255, 0),
    "blue": (0, 0, 255), "yellow": (255, 255, 0), "orange": (255, 165, 0),
    "purple": (128, 0, 128), "magenta": (255, 0, 255),
    "fuchsia": (255, 0, 255), "cyan": (0, 255, 255), "aqua": (0, 255, 255),
    "pink": (255, 192, 203), "white": (255, 255, 255),
    "darkred": (139, 0, 0), "crimson": (220, 20, 60),
    "violet": (238, 130, 238), "indigo": (75, 0, 130),
    "gold": (255, 215, 0), "amber": (255, 191, 0),
}
HUE_SLACK = 8.0
SAT_SLACK = 12.0
LEVEL_SLACK = 4


def looks_set(automations, scripts=None) -> dict[str, list[dict]]:
    """``{entity_id: [look]}`` — the colours (and the levels and effects
    with them) each automation and script turns a light on in, read off
    the step's own data (`shadow.would_set`). A step whose look is a
    template, or that names its light by area or device, is not read."""
    import shadow  # noqa: PLC0415 — panel-local, a leaf
    configs = [c for c in automations or () if isinstance(c, dict)]
    if isinstance(scripts, dict):
        configs += [{"actions": b.get("sequence")} for b in scripts.values()
                    if isinstance(b, dict)]
    out: dict[str, list[dict]] = {}
    for cfg in configs:
        for call in shadow.would_set(cfg):
            if str(call.get("service") or "") != "light.turn_on":
                continue
            data = call.get("data") or {}
            look = {k: data[k] for k in _LOOK_KEYS if k in data}
            if not any(k in look for k in _COLOUR_KEYS + ("effect",)):
                continue
            if re.search(r"\{[{%]", json.dumps(look, default=str)):
                continue
            for eid in call.get("entity_id") or ():
                if str(eid).startswith("light.") and look not in out.get(
                        str(eid), []):
                    out.setdefault(str(eid), []).append(look)
    return out


def _hs_of(look: dict):
    """A look's colour as (hue, saturation), or None when it gives none
    this can read."""
    import colorsys  # noqa: PLC0415

    if isinstance(look.get("hs_color"), (list, tuple)) \
            and len(look["hs_color"]) == 2:
        try:
            return float(look["hs_color"][0]), float(look["hs_color"][1])
        except (TypeError, ValueError):
            return None
    rgb = None
    for key in ("rgb_color", "rgbw_color", "rgbww_color"):
        if isinstance(look.get(key), (list, tuple)) and len(look[key]) >= 3:
            rgb = look[key][:3]
            break
    if rgb is None and look.get("color_name") is not None:
        rgb = _NAMED_RGB.get(str(look["color_name"]).strip().lower())
    if rgb is None:
        return None
    try:
        h, s, _v = colorsys.rgb_to_hsv(*(float(c) / 255.0 for c in rgb))
    except (TypeError, ValueError):
        return None
    return h * 360.0, s * 100.0


def holds_look(state: dict, looks) -> bool:
    """Whether a light that is on is in one of ``looks`` (`looks_set`):
    its colour, and the level and effect the look sets with it.
    Anything the look gives that this cannot read is not a match."""
    if not isinstance(state, dict) or str(state.get("state")) != "on":
        return False
    attrs = state.get("attributes") or {}
    for look in looks or ():
        if _in_look(attrs, look):
            return True
    return False


def _in_look(attrs: dict, look: dict) -> bool:
    if look.get("effect") is not None and str(attrs.get("effect")) != str(
            look["effect"]):
        return False
    if any(k in look for k in _COLOUR_KEYS):
        if "xy_color" in look and not any(k in look for k in _COLOUR_KEYS
                                          if k != "xy_color"):
            have, want = attrs.get("xy_color"), look["xy_color"]
            try:
                if not have or max(abs(float(a) - float(b))
                                   for a, b in zip(have, want)) > 0.01:
                    return False
            except (TypeError, ValueError):
                return False
        else:
            want = _hs_of(look)
            have = _hs_of({"hs_color": attrs.get("hs_color")}) if attrs.get(
                "hs_color") else _hs_of({"rgb_color": attrs.get("rgb_color")})
            if want is None or have is None:
                return False
            if not (want[1] < SAT_SLACK and have[1] < SAT_SLACK):
                gap = abs(want[0] - have[0]) % 360.0
                if min(gap, 360.0 - gap) > HUE_SLACK \
                        or abs(want[1] - have[1]) > SAT_SLACK:
                    return False
    if any(k in look for k in ("brightness_step", "brightness_step_pct")):
        return False                 # a step from wherever it was is no level
    level = look.get("brightness")
    if level is None and look.get("brightness_pct") is not None:
        try:
            level = round(float(look["brightness_pct"]) * 255 / 100)
        except (TypeError, ValueError):
            return False
    if level is not None:
        try:
            if abs(float(attrs.get("brightness")) - float(level)) > LEVEL_SLACK:
                return False
        except (TypeError, ValueError):
            return False
    return True


# ---------------------------------------------------------------------------
# Overrides — a person undoing an automation
# ---------------------------------------------------------------------------

AUTOMATED = ("automation", "script", "scene", "brain")
# A person putting something back, by hand or out loud. "Turn the hall light
# back on" said to a voice assistant a minute after the motion rule turned
# it off is the same disagreement as the switch on the wall, and the
# clearest one, because it was said in words. So is one pressed on a wall
# screen, which reaches Home Assistant as the screen's app.
PERSON_CAUSES = ("person", "voice", "app_account")


def find_overrides(actions: list[dict],
                   window_s: float = OVERRIDE_WINDOW_S) -> list[dict]:
    """Every time a person put back what something automated had just done.

    Evidence, not a verdict. Somebody turning a light off after a motion
    rule turned it on is the single clearest signal a house gives about an
    automation being wrong for it, and it is invisible in every other
    view: the automation ran, nothing errored, and the light is off.

    The state has to actually differ. An automation setting a light to on
    and a person pressing on again is agreement, and counting it as a
    fight would put the best-behaved automation in the house at the top of
    the list.
    """
    last_auto: dict[str, dict] = {}
    out: list[dict] = []
    for action in sorted(actions, key=lambda a: a["ts"]):
        eid = action["entity_id"]
        if action["cause"] in AUTOMATED:
            last_auto[eid] = action
            continue
        if action["cause"] not in PERSON_CAUSES:
            continue
        prior = last_auto.get(eid)
        if not prior:
            continue
        if action["ts"] - prior["ts"] > window_s:
            continue
        if action["state"] == prior["state"]:
            continue
        out.append({
            "ts": action["ts"],
            "entity_id": eid,
            "name": action["name"],
            "from_state": prior["state"],
            "to_state": action["state"],
            "by": prior["by"],
            "by_name": prior["by_name"],
            "by_cause": prior["cause"],
            "person": action["by_name"],
            "after_s": round(action["ts"] - prior["ts"], 1),
            "run": prior.get("run"),
        })
        # One automation move is undone once. Without this a person
        # nudging a dimmer three times counts as three fights.
        last_auto.pop(eid, None)
    return out


# How soon after one another the things one press or one scene moves report
# it. Each is measured from the one before, so a slow room is still one.
OCCASION_S = 2.0


def occasions(rows: list[dict]) -> list[list[dict]]:
    """The rows as the times something was put back, oldest first, each led
    by its shortest name.

    `find_overrides`, `find_conflicts` and the ledger keep a row for each
    entity, because what looks one entity up needs its own. One press that
    puts nine lights back is nine of those rows and one time somebody
    disagreed, so **whatever counts how often counts these, never the rows**.
    One occasion is one rule's one run (or the same rule undoing the same
    rule), put back by one person where the rows name one, each thing within
    `OCCASION_S` of the one before it and none of them twice.
    """
    latest: dict[tuple, list[dict]] = {}
    out: list[list[dict]] = []
    for row in sorted((r for r in rows or () if isinstance(r, dict)),
                      key=lambda r: float(r.get("ts") or 0)):
        key = (row.get("by") or row.get("by_name"), row.get("person"),
               int(row.get("run") or 0), row.get("first"), row.get("second"))
        have = latest.get(key)
        if (have and float(row.get("ts") or 0) - float(have[-1].get("ts") or 0)
                <= OCCASION_S
                and row.get("entity_id") not in
                {r.get("entity_id") for r in have}):
            have.append(row)
        else:
            latest[key] = [row]
            out.append(latest[key])

    def shortest(row: dict) -> tuple[int, str]:
        name = str(row.get("name") or row.get("entity_id") or "")
        return len(name), name

    return [sorted(rows, key=shortest) for rows in out]


def as_one(occasion: list[dict]) -> dict:
    """One of `occasions` as one row: its leading thing's, with every thing
    it put back under ``entities`` when there is more than one."""
    row = {k: v for k, v in occasion[0].items() if k != "run"}
    if len(occasion) > 1:
        row["entities"] = [
            {k: r[k] for k in ("entity_id", "name", "from_state", "to_state")
             if k in r} for r in occasion]
    return row


# How soon after a person moves what an automation is triggered by that
# automation's own move still counts as theirs. A rule answers its trigger
# in a second or two; this is room for a slow hub, not for a `delay:`.
RELAY_S = 15.0


def _by_a_person(action: dict, relayed, triggers, last_on) -> bool:
    """Whether this move is a person's — directly, or relayed through a rule.

    A rule that a person sets off by pressing something (a scene
    controller's button, a remote, a tag) is the person acting with an
    automation in between, so its move is theirs whatever the logbook's
    context says (``relayed``: the caller read that off the configs). And
    a rule that answers within `RELAY_S` of a person changing the thing it
    is triggered by (``triggers``: automation → the entities its triggers
    watch) — a room mode somebody picked in the UI — is the same one hop
    further back. A rule answering a rule is still a rule.
    """
    cause = action.get("cause")
    if cause in PERSON_CAUSES:
        return True
    if cause not in AUTOMATED:
        return False
    by = action.get("by") or ""
    if by in relayed:
        return True
    for watched in triggers.get(by) or ():
        seen = last_on.get(watched)
        if seen and seen[1] and 0 <= action["ts"] - seen[0] <= RELAY_S:
            return True
    return False


def _hands_off(prior: dict, action: dict, triggers: dict, feeds: dict) -> bool:
    """Whether the second rule answers something the first one set.

    "Bedtime" sets `input_select.house_mode` to night and turns the hall
    light on; "Night mode" is triggered by that selector and turns the
    light off. The light goes on then off inside the window, from two
    rules, in different states — and it is one rule handing over to
    another, built that way on purpose, not two rules fighting.
    ``feeds`` is automation → the entities its actions set (read off the
    configs by the caller, like ``triggers``); when the second rule
    watches one of them, its move follows from the first and is not a
    disagreement with it.
    """
    first = prior.get("by") or ""
    second = action.get("by") or ""
    return bool(set(triggers.get(second) or ())
                & set(feeds.get(first) or ()))


def find_conflicts(actions: list[dict],
                   window_s: float = OVERRIDE_WINDOW_S,
                   relayed=(), triggers: dict | None = None,
                   feeds: dict | None = None) -> list[dict]:
    """Every time one automation put back what another had just done.

    Deliberately not an override. A person undoing a rule is evidence the
    rule is wrong for this house; two rules undoing each other is neither
    of them being wrong on its own — they disagree, the entity ends up in
    whichever state happened to run last, and *nothing* reports it. Both
    automations ran, neither errored, and the light is in one of two
    states depending on the order two triggers fired in. It was named as
    a separate finding when the override rules were written and this is
    it.

    The same three rules apply, for the same reasons: inside the window,
    the state has to actually differ (two rules agreeing is not a fight),
    and one move is undone once. The fourth is new — **an automation
    cannot conflict with itself**, or a rule that sets a light on and
    then off within one run reports itself as its own opponent.

    ``relayed`` and ``triggers`` are what the miner cannot see from the
    logbook alone (see `_by_a_person`): a move a person made through a
    rule ends the pairing exactly as a press on the entity itself does.
    Both default to nothing, which is the miner's own answer. ``feeds``
    is the third thing only the configs know (see `_hands_off`): a rule
    triggered by what the previous rule set is that rule's follow-on.
    """
    relayed = set(relayed or ())
    triggers = triggers or {}
    feeds = feeds or {}
    last_auto: dict[str, dict] = {}
    last_on: dict[str, tuple[float, bool]] = {}
    out: list[dict] = []
    for action in sorted(actions, key=lambda a: a["ts"]):
        eid = action["entity_id"]
        person = _by_a_person(action, relayed, triggers, last_on)
        last_on[eid] = (action["ts"], person)
        if person or action["cause"] not in AUTOMATED:
            # A person's move is not a conflict, and it ends the pairing:
            # what follows answers the person, not the earlier rule.
            last_auto.pop(eid, None)
            continue
        prior = last_auto.get(eid)
        last_auto[eid] = action
        if not prior:
            continue
        if action["ts"] - prior["ts"] > window_s:
            continue
        if action["state"] == prior["state"]:
            continue
        first = prior.get("by") or prior.get("by_name") or ""
        second = action.get("by") or action.get("by_name") or ""
        if not first or not second or first == second:
            continue
        if _hands_off(prior, action, triggers, feeds):
            continue
        out.append({
            "ts": action["ts"],
            "entity_id": eid,
            "name": action["name"],
            "first": first,
            "first_name": prior.get("by_name") or first,
            "first_state": prior["state"],
            "second": second,
            "second_name": action.get("by_name") or second,
            "second_state": action["state"],
            "after_s": round(action["ts"] - prior["ts"], 1),
        })
        last_auto.pop(eid, None)
    return out


def automation_moves(actions: list[dict]) -> dict[str, int]:
    """How many runs of each automation changed something in this window.

    The denominator, in runs because `occasions` is: over single moves, a
    rule that sets nine lights and is undone every time it runs would read
    as undone one time in nine. A count with nothing under it is not
    evidence: three undos of a rule that ran three times is a rule that is
    wrong for this house, and three undos of one that ran three hundred
    times is a person having an unusual Tuesday. Nothing could tell those
    apart.

    Keyed the same way the overrides are (`by`, falling back to `by_name`)
    so the two can be divided without a join that could mismatch.
    """
    runs: dict[str, set] = {}
    for action in actions or []:
        if action.get("cause") != "automation":
            continue
        key = action.get("by") or action.get("by_name") or ""
        if key:
            runs.setdefault(key, set()).add(action.get("run", action["ts"]))
    return {key: len(seen) for key, seen in runs.items()}


# ---------------------------------------------------------------------------
# One entity's story
# ---------------------------------------------------------------------------

def explain(actions: list[dict], entity_id: str, limit: int = 12) -> list[dict]:
    """The most recent changes to one entity, newest first.

    This is the whole of "why did that happen" that arithmetic can
    answer: what it became, when, and what did it. Whether the automation
    that did it was *right* to is a question for the model, and it reads
    this rather than guessing from a state.
    """
    rows = [a for a in actions if a["entity_id"] == entity_id]
    rows.sort(key=lambda a: a["ts"], reverse=True)
    return rows[:limit]


# ---------------------------------------------------------------------------
# The one thing here that touches the network
# ---------------------------------------------------------------------------

async def fetch_logbook(session, start: float, end: float,
                        entity_id: str = "", timeout: int = 90) -> list[dict]:
    """Raw logbook entries for a window, or ``None`` if it cannot be read.

    ``None`` and ``[]`` are different answers and both happen: a house
    where nothing changed overnight returns an empty list, and a house
    with the ``logbook`` integration left out of ``configuration.yaml``
    answers 404. Only the first may be reported as "nothing happened" —
    the same rule the checks snapshot applies to every key it fetches.

    aiohttp and ``ha_data`` are imported here rather than at module level
    so the mining half stays importable — and testable — without the
    add-on's runtime.
    """
    import ha_data  # noqa: PLC0415 — see docstring

    def iso(value: float) -> str:
        return dt.datetime.fromtimestamp(value, dt.timezone.utc).isoformat()

    params = {"end_time": iso(end)}
    if entity_id:
        # Refused rather than sent. The caller validates too — this is the
        # last line before the request leaves, and a barrier that is only
        # at the edge is a barrier the next caller forgets. What it is
        # NOT is the thing keeping the value out of the URL: that is
        # `params`, which the client encodes. A guard and an encoder
        # answer different halves — "was this answerable" and "can this
        # change what was asked" — and only the second is a safety
        # property.
        if not is_entity_id(entity_id):
            # The value itself is deliberately not logged. The caller is
            # told what it sent (the route answers 400 with it); a log
            # line is read by somebody else later, and a refused string is
            # the last thing that should be able to write into one.
            log.info("refusing a logbook fetch: %d characters that are not "
                     "an entity id", len(entity_id))
            return None
        params["entity"] = entity_id
    try:
        raw = await ha_data._rest_get(session, f"/logbook/{iso(start)}",
                                      timeout=timeout, params=params)
    except Exception as exc:  # noqa: BLE001 — every failure is "cannot look"
        log.info("logbook unavailable: %s", exc)
        return None
    if not isinstance(raw, list):
        # An envelope this does not know is not an empty logbook.
        log.info("logbook answered %s, not a list", type(raw).__name__)
        return None
    return raw


async def household_users(session) -> dict[str, dict]:
    """`{user id: {"name", "app", "made"}}`, so an action can say who rather
    than a uuid, and never call an app a person. ``app`` is Home Assistant's
    own mark for a user it made itself (`system_generated`): the
    Supervisor's, which brAIn and every other app call as, or the cloud's.
    ``made`` is one an integration made for its app (a wall screen's, #3254):
    an account with no way to sign in that belongs to no `person`. Told by
    those two, never by its name; where Home Assistant does not say how an
    account signs in, or who the persons are, it is left a person.

    Best effort on purpose: `config/auth/list` is an admin command and a
    token that cannot run it should cost the timeline the *names*, not the
    attribution. An unnamed person is still a person.
    """
    import ha_data  # noqa: PLC0415 — see `fetch_logbook`

    try:
        rows, persons = await ha_data._ws_commands(
            session, [{"type": "config/auth/list"}, {"type": "person/list"}])
    except Exception:  # noqa: BLE001
        return {}
    owners = {str(p.get("user_id")) for kind in persons.values()
              if isinstance(kind, list) for p in kind
              if isinstance(p, dict) and p.get("user_id")} \
        if isinstance(persons, dict) else None
    return {str(r["id"]): {"name": str(r.get("name") or ""),
                           "app": bool(r.get("system_generated")),
                           "made": owners is not None
                           and not r.get("system_generated")
                           and not r.get("is_owner")
                           and r.get("credentials") == []
                           and str(r["id"]) not in owners}
            for r in rows if isinstance(r, dict) and r.get("id")} \
        if isinstance(rows, list) else {}


async def collect(session, start: float, end: float,
                  entity_id: str = "") -> dict:
    """Fetch a window and mine it. ``available`` is False when the logbook
    could not be read, and every reader has to branch on it. ``apps`` is
    the users that are apps, by id, and who each counts as for `said_cause`.

    ``entity_id`` filters at the logbook rather than after it, which is
    what makes "why is this one thing the way it is" a cheap question on
    a window that is expensive to fetch whole.
    """
    entries = await fetch_logbook(session, start, end, entity_id)
    users = await household_users(session)
    apps = {uid: "house" if user["app"] else ""
            for uid, user in sorted(users.items()) if user["app"] or user["made"]}
    if entries is None:
        return {"available": False, "error": "logbook could not be read",
                "actions": [], "overrides": [], "conflicts": [],
                "lifecycle": [], "starts": [], "apps": apps,
                "moves": {}, "counts": count_causes([]),
                "capped": False, "start": start, "end": end}
    mined = mine(entries, users, read_ledger(start))
    return {
        "available": True,
        "error": "",
        "start": start,
        "end": end,
        "actions": mined["actions"],
        "capped": mined["capped"],
        "counts": mined["counts"],
        "lifecycle": lifecycle(entries),
        "overrides": find_overrides(mined["actions"]),
        "conflicts": find_conflicts(mined["actions"]),
        # The denominator rides beside the overrides rather than being
        # recomputed by whoever divides by it: they are counted off the
        # same mined list over the same window, and two passes over the
        # same data is two chances to disagree about the window.
        "moves": automation_moves(mined["actions"]),
        "starts": ha_starts(entries),
        "apps": apps,
    }
