"""Something to do now and undo later, without writing an automation.

*"Water the garden for 90 minutes."* *"In an hour turn on the porch
light."* Neither is a rule about the house: each is a couple of service
calls at two moments, asked for by somebody who is there. Until this
module the interpreter read them as a one-off and brAIn drafted a run-once
automation that waited on a card for somebody to accept it — a file
written into `automations.yaml`, a reload, a verification and a press,
for something the person had already said in as many words. These are
**timed actions**: a short list of steps brAIn runs itself, listed in ⚙ ›
Scheduled events (the name a person reads), each one stoppable.

(The automation listener's task folder is "tasks"; these are not those.)

Six rules.

**Words become steps in one cheap tool-less run, and code decides.** The
`timed` job is handed the sentence and the controllable entities the
house has, and answers with steps under a schema (:data:`SCHEMA`). Every
step is then checked here (:func:`build`): its service through
`plan_ops.clean_op` — the same reader a fix's `call_service` op goes
through, so the refused domains, the security-reducing services, the
same-domain rule and the no-area-target rule are one rule and not two —
and then against the house: each entity has to exist in the states read
for this request, none may be on the protected list or be the tripwire,
and none may be a garage, door or gate cover being opened
(`unfix.OPENING_COVER_CLASSES`). A service that runs OTHER things
(:data:`RUNS_OTHER_THINGS`: a script, a scene, an automation, a button)
is refused, because what it reaches cannot be checked from the step. A
sentence that is not something to do on a timer, or that the run could
not read, is handed back so the caller does what it did before; a step
refused for safety is said, never handed to the automation path, which
would offer the same thing as a card.

**Each step goes through the chokepoint every panel call goes through.**
The loop in the server carries a step out with `typed_fix.execute`: the
protected list and the tripwire are asked again at that moment, the
before-state is read, and the call is written to the action ledger under
the channel `timed`, so the Timeline attributes it to brAIn. The step is
also re-checked here (:func:`check_step`) against the entity's state as
it is now, because a cover's class or the protected list may have changed
since the sentence was read.

**Never hours late** (:func:`decide`). A step whose moment passed while
the add-on was down is run on the next tick if it is under
:data:`LATE_S` late, or if a later step in the same task is still to come
(the window it belongs to is still open — the valve can still run the
rest of its ninety minutes). Otherwise it is recorded as missed and the
task's other ordinary steps with it. The task's FINAL step, when it is
the one that puts the house back (`ends`, the valve turned off), is run
however late it is and only if something before it ran: it is the step
that stops a thing that would otherwise go on, so the later it is the
more it is owed.

**A failure is recorded on the step and said once.** The step carries the
reason; the task's later ordinary steps are skipped and its final `ends`
step still runs at its time, so whatever did happen is put back. A call
that was sent and came back as an error counts as something that may have
happened (:func:`_may_have_run`): a slow valve opens after the call gave up
on it. The server says it once per step (:func:`to_say`), and counts it as
said only when a phone was sent it.

**An ending is tried again** (:func:`after_try`, `timed_tries`). It stays
pending with when it is next tried, and is looked at again after it went
through; what somebody changed since is left alone. A step that is not the
ending is never made twice: it waits only while nothing was sent, and no
longer than :data:`LATE_S`.

**Stop runs the ending.** Stopping a task cancels every pending step and,
when the task has an `ends` step and something before it ran, runs that
step at once: stopping the watering turns the valve off. An ending that is
already being tried again is what a second Stop cancels.

The store is `/data/timed-actions.json`: capped (:data:`MAX_LIVE` live,
:data:`MAX_ROWS` kept), written through `atomic_write`, read back after a
restart.

Stdlib only, plus the panel's own modules.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

import atomic_write
import automation_writer
import consequence
import plan_ops
import prompt_kit
import textclip
import timed_tries
import unfix

STORE = Path(os.environ.get("BRAIN_TIMED_FILE", "/data/timed-actions.json"))

# How many may be waiting or running at once. Past this the list has
# stopped being a short list of things about to happen, and the add is
# refused rather than room made — `todo_store`'s rule.
MAX_LIVE = 10
# Finished ones are kept, newest first, so "did that run?" has an answer.
MAX_ROWS = 40
MAX_STEPS = 6
# A timed action is about the next day at most. Anything longer is a rule.
MAX_AFTER_MIN = 24 * 60
MAX_TITLE = 120
MAX_SAID = 300
MAX_WHY = 600                   # one step about several things says two
MAX_CANDIDATES = 250
# A step this late is still on time enough to run.
LATE_S = 300
TIMEOUT_S = 45

STATUSES = ("scheduled", "running", "done", "stopped", "missed", "failed")
LIVE = frozenset({"scheduled", "running"})
STEP_STATUSES = ("pending", "done", "failed", "skipped", "missed", "stopped")

# The domains a sentence can be about. Readings, people and the house's
# own machinery are not things to switch on for an hour.
CONTROLLABLE = frozenset({
    "light", "switch", "fan", "cover", "valve", "climate", "media_player",
    "humidifier", "water_heater", "vacuum", "lawn_mower", "input_boolean",
    "siren", "lock", "alarm_control_panel", "number", "select",
    "input_number", "input_select",
})
# Services whose reach is whatever SOMETHING ELSE says: a script's actions,
# a scene's states, an automation's actions, whatever a button is wired to.
# A step names the things it changes, so these are refused whole.
RUNS_OTHER_THINGS = frozenset({"script", "scene", "automation", "button",
                               "input_button"})
# A cover of one of these classes is a way into the house: only closing or
# stopping one is a step brAIn takes on a timer.
COVER_SAFE_SERVICES = frozenset({"close_cover", "stop_cover",
                                 "close_cover_tilt", "stop_cover_tilt"})
# One list with Undo's restore rule, which never opens one either.
OPENING_COVER_CLASSES = unfix.OPENING_COVER_CLASSES

_LOCK = threading.Lock()


class Refused(ValueError):
    """A step brAIn will not take. The message is the sentence."""


# ---------------------------------------------------------------------------
# The run that reads the sentence
# ---------------------------------------------------------------------------

# Model-facing: code checks every step before anything runs; the person
# never reads this run's words except the title. A tool-less schema run.
SYSTEM = prompt_kit.assemble(
    "You turn one thing a homeowner asked their smart home to do into a "
    "short list of timed steps — what to call, on which devices, and how "
    "many minutes from now. You do not act; code checks every step and "
    "runs it.",
    inputs=(
        "You are given what they asked and the devices the house has, each "
        "as its entity id and its name."),
    tools="none",
    good=(
        "One step per moment something changes, each naming the devices "
        "by their entity ids from the list and a service of that device's "
        "own kind. When the request is for a while (\"for 90 minutes\"), "
        "the last step puts it back and has ends: true."),
    example=(
        "\"Water the garden for 90 minutes\" with valve.garden_zone_1 "
        "(Garden zone 1) → title \"Water the garden for 90 minutes\", steps "
        "[{after_minutes: 0, domain: valve, service: open_valve, entities: "
        "[valve.garden_zone_1]}, {after_minutes: 90, domain: valve, "
        "service: close_valve, entities: [valve.garden_zone_1], ends: "
        "true}]. \"In an hour turn on the porch light\" → one step, "
        "after_minutes 60, light.turn_on."),
    rules="""\
- timed is false when the request is not something to do now or after a
  delay — when it waits for something to happen ("when the guests
  leave"), or should happen every time ("every evening") — and then the
  steps are empty.
- Use only entity ids from the list. A device the list does not have is
  timed false.
- after_minutes is from now, 0 to 1440.
- Never unlock, open a garage, door or gate, or disarm an alarm.
- title is their request said back in a few plain words.""",
    person_facing=False,
)

SCHEMA = {
    "type": "object",
    "properties": {
        "timed": {"type": "boolean"},
        "title": {"type": "string"},
        "steps": {
            "type": "array",
            "maxItems": MAX_STEPS,
            "items": {
                "type": "object",
                "properties": {
                    "after_minutes": {"type": "number", "minimum": 0,
                                      "maximum": MAX_AFTER_MIN},
                    "domain": {"type": "string"},
                    "service": {"type": "string"},
                    "entities": {"type": "array", "items": {"type": "string"},
                                 "maxItems": plan_ops.MAX_ENTITIES},
                    "data": {"type": "object"},
                    "ends": {"type": "boolean"},
                },
                "required": ["after_minutes", "domain", "service", "entities"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["timed", "steps"],
    "additionalProperties": False,
}

_WORD_RE = re.compile(r"[a-z0-9]+")


def _name_of(row: dict) -> str:
    attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) \
        else {}
    return " ".join(str(attrs.get("friendly_name") or "").split())[:80]


def candidates(states: dict, sentence: str,
               cap: int = MAX_CANDIDATES) -> list[tuple[str, str]]:
    """The controllable entities to offer the run, the likeliest first.

    `states` is `{entity_id: state row}`. An entity whose name or id shares
    a word with the sentence goes ahead of the rest, so the cap takes the
    ones the sentence is about; ties sort by id so a pass is repeatable.
    """
    words = set(_WORD_RE.findall(str(sentence or "").lower()))
    scored = []
    for eid, row in (states or {}).items():
        if not isinstance(row, dict) or "." not in str(eid):
            continue
        if eid.split(".", 1)[0] not in CONTROLLABLE:
            continue
        name = _name_of(row)
        hits = len(words & set(_WORD_RE.findall((name + " " + eid).lower())))
        scored.append((-hits, eid, name))
    scored.sort()
    return [(eid, name) for _h, eid, name in scored[:cap]]


def prompt(sentence: str, offered: list[tuple[str, str]],
           clock: str = "") -> str:
    """The run's input. `clock` is the house's local time now, without
    which "at 11pm" has no answer in minutes from now."""
    lines = [f"They asked: “{str(sentence or '')[:MAX_SAID]}”"]
    if clock:
        lines.append(f"It is {clock} now.")
    lines.append("The devices (entity id — name):")
    lines += [f"- {eid} — {name or 'no name'}" for eid, name in offered]
    if not offered:
        lines.append("- none")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Checking a step
# ---------------------------------------------------------------------------

def _cover_class(row: dict | None) -> str:
    attrs = (row or {}).get("attributes") if isinstance(row, dict) else {}
    return str((attrs or {}).get("device_class") or "").lower()


def _reached(step: dict) -> list[str]:
    """Every entity a step touches: the ones it acts on, and any its data
    names (the speakers a `join` groups), which the service reaches too."""
    named, loose = consequence.payload_entities(step.get("data") or {})
    return list(dict.fromkeys(str(e).strip().lower() for e in
                              [*(step.get("entities") or []), *named, *loose]))


def check_step(step: dict, states: dict, protected=None,
               honeytokens=()) -> dict:
    """One step, normalised and checked against the house, or `Refused`.

    `states` is `{entity_id: state row}` as read for THIS check: at build
    time the request's read, at run time a fresh read of the step's own
    entities. An entity missing from it does not exist (or could not be
    seen), and a step about something brAIn cannot see is not taken.
    """
    pair = tuple(str(step.get(k) or "").strip().lower()
                 for k in ("domain", "service"))
    if pair in plan_ops.SECURITY_REDUCING:
        # `clean_op` refuses these too; this is the sentence a person hears.
        raise Refused("that makes the house less secure, and brAIn never does "
                      "that on a timer")
    op = plan_ops.clean_op({"op": "call_service",
                            "domain": step.get("domain"),
                            "service": step.get("service"),
                            "entities": step.get("entities"),
                            "data": step.get("data") or {}})
    domain, service = op["domain"], op["service"]
    if domain in RUNS_OTHER_THINGS:
        raise Refused(f"a {domain} runs other things brAIn cannot check from "
                      "here, so it is not a timed step — name the devices "
                      "themselves")
    for eid in op["entities"]:
        row = states.get(eid) if isinstance(states, dict) else None
        if not isinstance(row, dict):
            raise Refused(f"brAIn cannot see {_spoken(eid)} in Home Assistant, "
                          "so it will not act on it")
        if domain == "cover" and service not in COVER_SAFE_SERVICES \
                and _cover_class(row) in OPENING_COVER_CLASSES:
            raise Refused(f"{_name_of(row) or _spoken(eid)} is a way into the house, "
                          "and brAIn only ever closes one on a timer")
    reached = _reached(op)
    why = plan_ops.protected_refusal([{**op, "entities": reached}], protected,
                                     honeytokens)
    if why:
        # `protected_refusal` is the rule; the sentence is this module's,
        # because a person reads it: the device by its name, and the
        # tripwire by nothing at all.
        tokens = {str(t).lower() for t in honeytokens or ()}
        if any(e in tokens for e in reached):
            raise Refused("that is a device brAIn never acts on")
        named = next((e for e in reached
                      if automation_writer.is_protected(
                          e, automation_writer.protected_patterns(protected))),
                     "")
        if named:
            row = states.get(named) or {}
            raise Refused(f"{_name_of(row) or _spoken(named)} is on the "
                          "protected entities list, so brAIn will not act "
                          "on it")
        raise Refused(why)
    return op


def build(answer, sentence: str, states: dict, *, protected=None,
          honeytokens=(), now: float | None = None, via: str = "") -> dict:
    """A task from the run's answer, or `Refused`, or None.

    None is "not a timed action" — the run said timed false, or answered
    nothing readable, or named no step — and the caller does what it did
    before this module existed. `Refused` is a step brAIn will not take,
    and its message is said to the person.
    """
    now = time.time() if now is None else float(now)
    if not isinstance(answer, dict) or answer.get("timed") is not True:
        return None
    raw = answer.get("steps")
    if not isinstance(raw, list) or not raw:
        return None
    if len(raw) > MAX_STEPS:
        raise Refused(f"a scheduled event has at most {MAX_STEPS} steps")
    steps = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        after = item.get("after_minutes")
        if isinstance(after, bool) or not isinstance(after, (int, float)):
            return None
        if not 0 <= after <= MAX_AFTER_MIN:
            raise Refused("a scheduled event happens within the next day; "
                          "anything longer is a rule brAIn can write as an "
                          "automation")
        try:
            op = check_step(item, states, protected, honeytokens)
        except plan_ops.Refused as exc:
            raise Refused(str(exc)) from None
        steps.append({"at": int(now + float(after) * 60),
                      "domain": op["domain"], "service": op["service"],
                      "entities": op["entities"], "data": op["data"],
                      # What each is called now, so the list reads in names
                      # before any checks pass has named the house.
                      "names": {e: _name_of(states[e]) for e in op["entities"]
                                if _name_of(states[e])},
                      "ends": item.get("ends") is True,
                      "status": "pending"})
    steps.sort(key=lambda s: s["at"])
    ends = [i for i, s in enumerate(steps) if s["ends"]]
    if len(ends) > 1 or (ends and ends[0] != len(steps) - 1) or \
            (ends and len(steps) == 1):
        # Only the last step can be the one that puts the house back, and
        # a single step has nothing before it to undo.
        for s in steps:
            s["ends"] = False
        if ends and len(steps) > 1:
            steps[-1]["ends"] = True
    title = textclip.clip(" ".join(str(answer.get("title") or "").split())
                          or " ".join(str(sentence or "").split()), MAX_TITLE)
    return {"title": title,
            "said": textclip.clip(" ".join(str(sentence or "").split()),
                                  MAX_SAID),
            "via": str(via or "")[:32], "created": int(now),
            "status": "scheduled", "steps": steps}


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def _whole(row) -> bool:
    """Whether a stored row can be read at all: one with no status or no
    time on it, or on a step, is left out, so the others still run."""
    return (isinstance(row, dict) and isinstance(row.get("id"), int)
            and row.get("status") in STATUSES
            and isinstance(row.get("steps"), list) and all(
                isinstance(s, dict) and s.get("status") in STEP_STATUSES
                and type(s.get("at")) in (int, float) for s in row["steps"]))


def _read() -> list[dict]:
    try:
        rows = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rows if _whole(r)] if isinstance(rows, list) else []


def _write(rows: list[dict]) -> None:
    live = [r for r in rows if r.get("status") in LIVE]
    done = sorted((r for r in rows if r.get("status") not in LIVE),
                  key=lambda r: -int(r.get("created") or 0))
    keep = live + done[:max(0, MAX_ROWS - len(live))]
    keep.sort(key=lambda r: -int(r.get("created") or 0))
    atomic_write.write_store(STORE, keep, indent=1)


def load() -> list[dict]:
    with _LOCK:
        return _read()


def get(task_id: int) -> dict | None:
    for row in load():
        if row.get("id") == task_id:
            return row
    return None


def add(task: dict) -> dict | None:
    """Store a built task. None when :data:`MAX_LIVE` are already waiting."""
    with _LOCK:
        rows = _read()
        if sum(1 for r in rows if r.get("status") in LIVE) >= MAX_LIVE:
            return None
        task_id = int(task.get("created", time.time()) * 1000)
        taken = {r.get("id") for r in rows}
        while task_id in taken:
            task_id += 1
        row = {**task, "id": task_id}
        rows.append(row)
        _write(rows)
        return row


def _update(task_id: int, change) -> dict | None:
    with _LOCK:
        rows = _read()
        for row in rows:
            if row.get("id") == task_id:
                change(row)
                _settle(row)
                _write(rows)
                return row
    return None


def _settle(row: dict) -> None:
    """The task's status, read off its steps."""
    states = [s.get("status") for s in row["steps"]]
    if "pending" in states:
        row["status"] = "running" if any(
            s in ("done", "failed") for s in states) else "scheduled"
        return
    if row.get("stopped_at"):
        # A Stop whose ending never went through left something on.
        row["status"] = "failed" if any(
            s.get("ends") and s.get("status") == "failed"
            for s in row["steps"]) else "stopped"
    elif "failed" in states:
        row["status"] = "failed"
    elif "missed" in states:
        # A step that came too late to run is the answer to "did it
        # happen", even where an ending put the house back after it.
        row["status"] = "missed"
    elif "done" in states:
        row["status"] = "done"
    else:
        row["status"] = "missed"


def _may_have_run(step: dict) -> bool:
    """Whether a step's call was sent, so the house may have changed.

    `failed` is included, because an error coming back is not the device
    staying as it was: a valve whose call timed out may be open. `unsent`
    marks the one failure that did nothing, a step refused before its call.
    """
    status = step.get("status")
    return status == "done" or (status == "failed" and not step.get("unsent"))


def decide(task: dict, index: int, now: float) -> str:
    """What to do with a due step: `run`, `missed` or `skip`.

    The never-hours-late rule (module docstring). `skip` is a step that
    will not run because of what happened earlier in the task.
    """
    steps = task["steps"]
    step = steps[index]
    before = steps[:index]
    ran = any(_may_have_run(s) for s in before)
    broke = any(s.get("status") in ("failed", "missed", "skipped")
                for s in before)
    if step.get("ends"):
        return "run" if ran else "skip"
    if broke:
        return "skip"
    late = now - int(step["at"])
    if late <= LATE_S:
        return "run"
    later_open = any(int(s["at"]) > now for s in steps[index + 1:])
    return "run" if later_open else "missed"


def _next_at(step: dict) -> int:
    """When a pending step is next up: its moment, or its next try."""
    return max(int(step["at"]), int(step.get("next_try") or 0))


def ready(row: dict, index: int, now: float) -> bool:
    """Whether this step is up. Never ahead of one before it that is still
    waiting: an ending that ran first would leave on what came after it."""
    if row.get("status") not in LIVE:
        return False
    waits = [s for s in row["steps"][:index + 1]
             if s.get("status") == "pending"]
    return bool(waits) and waits[0] is row["steps"][index] \
        and _next_at(waits[0]) <= now


def due(now: float) -> list[tuple[int, int]]:
    """`(task id, step index)` for every pending step whose moment came."""
    return sorted((row["id"], i) for row in load()
                  for i, step in enumerate(row["steps"])
                  if step.get("status") == "pending" and _next_at(step) <= now)


def away(now: float) -> list[tuple[int, int, list]]:
    """`(task id, step index, what it is still for)` for every step whose last
    try did not find all of its things there: it is tried again as soon as
    they are back (:func:`try_now`), before its next try is up."""
    return [(row["id"], i, list(step.get("owed") or step.get("entities") or []))
            for row in load() for i, step in enumerate(row["steps"])
            if step["status"] == "pending" and step.get("tries")
            and not step.get("looked") and _next_at(step) > now]


def try_now(task_id: int, index: int, now: float) -> dict | None:
    return _update(task_id, lambda row: row["steps"][index].update(
        next_try=int(now)))


def mark_step(task_id: int, index: int, status: str, *, error: str = "",
              now: float | None = None) -> dict | None:
    """A step that ended without being tried: missed, or not needed."""
    if status not in STEP_STATUSES:
        raise ValueError(status)
    stamp = int(time.time() if now is None else now)
    return _update(task_id, lambda row: _end(row, index, status, error, stamp))


def _end(row: dict, index: int, status: str, why: str, now: float) -> None:
    step = row["steps"][index]
    step["status"] = status
    step["when"] = int(now)
    step.pop("next_try", None)
    row.pop("error", None)
    step.pop("error", None)
    if why:
        step["error"] = textclip.clip(str(why), MAX_WHY)
    # The task's own reason is its first step that went wrong.
    for each in row["steps"]:
        if each.get("error") and each.get("status") in ("failed", "missed"):
            row["error"] = each["error"]
            break


def both(*said) -> str:
    """Two reasons in one text: a step about several things can have one."""
    return " ".join(f"{str(one).rstrip('.')}." for one in said if one)[:-1]


def _look_on(step: dict, looks, watch, held=(), seen=()) -> None:
    """What of an ending is still looked at, and when."""
    if looks and watch:
        watch = list(dict.fromkeys(watch))
        step.update(looks=[int(at) for at in looks], watch=watch,
                    held=[e for e in held if e in watch],
                    seen=[e for e in seen if e in watch])
    else:
        for key in ("looks", "watch", "held", "seen"):
            step.pop(key, None)


def after_try(task_id: int, index: int, out: dict, now: float) -> dict | None:
    """Keep how one try of a step went. ``out`` is
    `areas.timed._run_timed_step`'s: ``how`` it went (``done``, ``left`` for
    what somebody changed since, or ``failed``) and why, whether a call was
    ``sent``, whether that is ``final``, whether Home Assistant was there to
    be asked (``home``), and what is still ``owed``. ``unsure`` is what to say
    about things that changed since and name nobody: a step with one never
    ends as done, however the rest of it went. ``watch`` is what a call has
    reached, looked at from now on even while the rest is still tried, and
    ``shut`` what had closed by then and has to stay so.
    """
    def change(row):
        step = row["steps"][index]
        step.setdefault("tried_from", int(now))
        sent, shut = out.get("watch") or [], out.get("shut") or []
        if step.get("ends") and (sent or shut):
            def beside(key):    # of the others it is still looking at
                return [*(e for e in step.get(key) or [] if e not in sent),
                        *shut]
            _look_on(step, [now + s for s in timed_tries.LOOKS_S],
                     [*sent, *beside("watch")], beside("held"), beside("seen"))
        for key in ("looked", "call_id", "call_user", "call_at", "call_end",
                    "call_ts"):
            if key in out:
                step[key] = out[key]
        for eid, had in (out.get("was") or {}).items():
            if had:                     # before the first call to reach it
                step.setdefault("was", {}).setdefault(eid, had)
        if out["how"] == "done" and "call_at" in out:
            step["taken"] = int(step.get("taken") or 0) + 1
        if out.get("unsure"):
            step["unsure"] = both(step.get("unsure"), out["unsure"])
        if out.get("unsure") or out["how"] == "left":
            step.pop("undone", None)    # not all of it got there
        if out["how"] != "failed" and step.get("unsure"):
            _end(row, index, "failed", step.pop("unsure"), now)
            step.pop("owed", None)
            if not step.get("ends") and "call_at" not in out:
                step["unsent"] = True   # it is tried again only while unsent
            return
        if out["how"] != "failed":
            _end(row, index, "done" if out["how"] == "done" else "skipped",
                 out.get("why") or "", now)
            step.pop("owed", None)
            return
        step["tries"] = int(step.get("tries") or 0) + 1
        # The clock for giving up starts once there is somebody to ask.
        if not out.get("home") or "asked_from" not in step:
            step["asked_from"] = int(now)
        again = timed_tries.next_try(step["tries"], now)
        if step.get("ends"):
            may = again - step["asked_from"] <= timed_tries.GIVE_UP_S
        else:
            later = [int(s["at"]) for s in row["steps"][index + 1:]]
            may = not out.get("sent") and again < min(
                [step["tried_from"] + LATE_S, *later])
        if out.get("final") or not may:
            _end(row, index, "failed", both(
                out.get("why") or "a step failed", step.pop("unsure", "")), now)
            step.pop("undone", None)
            if not out.get("sent"):
                step["unsent"] = True
            return
        step.update(status="pending", next_try=again,
                    error=textclip.clip(str(out.get("why") or ""), 300))
        if out.get("owed"):
            step["owed"] = list(out["owed"])
    return _update(task_id, change)


# ---------------------------------------------------------------------------
# After an ending went through: did it hold?
# ---------------------------------------------------------------------------

def looks_due(now: float) -> list[tuple[int, int]]:
    """`(task id, step index)` for every ending to look at again."""
    return [(row["id"], i) for row in load()
            for i, step in enumerate(row["steps"])
            if step.get("looks") and int(step["looks"][0]) <= now]


def looked(task_id: int, index: int, *, watch=(), held=(),
           seen=()) -> dict | None:
    """One look is over: ``watch`` is what the next one is about, ``held``
    those of it that had got there or were on their way, and ``seen`` those
    that came to rest there."""
    return _update(task_id, lambda row: _look_on(
        row["steps"][index], (row["steps"][index].get("looks") or [])[1:],
        watch, held, seen))


def once_more(task_id: int, index: int, now: float, *, watch=(), held=(),
              seen=()) -> dict | None:
    """An ending that was taken and is not there is about to be made once
    more. ``watch`` is what else of it is still looked at (`looked`)."""
    def change(row):
        step = row["steps"][index]
        step["again"] = True
        _look_on(step, (step.get("looks") or [])[1:]
                 or [now + timed_tries.LOOKS_S[0]], watch, held, seen)
    return _update(task_id, change)


def did_not_hold(task_id: int, index: int, now: float, why: str, *,
                 undone: bool = False) -> dict | None:
    """An ending that was taken and is not there, and that is the end of it:
    ``undone`` where all of it got there and changed again. While some of it
    is still being tried, it is said with how that ends."""
    def change(row):
        step = row["steps"][index]
        _look_on(step, (), ())
        step.pop("told", None)
        if undone and step["status"] in ("done", "pending"):
            step["undone"] = True
        if step["status"] == "pending":
            step["unsure"] = both(step.get("unsure"), why)
            return
        failed = step["status"] == "failed"
        _end(row, index, "failed",
             both(step.get("error") if failed else "", why), now)
    return _update(task_id, change)


# ---------------------------------------------------------------------------
# What somebody is owed a message about
# ---------------------------------------------------------------------------

TRYING, FAILED, LANDED = "trying", "failed", "landed"


def to_say(row: dict) -> tuple[int, str] | None:
    """`(step, what)` for the one thing about a task nobody has been told:
    a step that failed, an ending still being tried after a while, and one
    that went through after somebody was told it had not."""
    if row.get("notified") is True:
        return None             # told, before each step kept its own
    for i, step in enumerate(row["steps"]):
        told, status = step.get("told"), step.get("status")
        if status == "failed" and told != FAILED:
            return i, FAILED
        if status == "pending" and not told \
                and int(step.get("tries") or 0) >= timed_tries.TELL_AFTER:
            return i, TRYING
        if status == "done" and told == TRYING:
            return i, LANDED
    return None


def say_due(now: float) -> list[tuple[dict, int, str]]:
    out = []
    for row in load():
        owed = to_say(row)
        if owed and int(row["steps"][owed[0]].get("tell_at") or 0) <= now:
            out.append((row, *owed))
    return out


def said(task_id: int, index: int, what: str) -> dict | None:
    def change(row):
        step = row["steps"][index]
        step["told"] = what
        step.pop("tell_at", None)
        step.pop("tell_since", None)
    return _update(task_id, change)


def say_later(task_id: int, index: int, since: float, at: float) -> dict | None:
    return _update(task_id, lambda row: row["steps"][index].update(
        tell_since=int(since), tell_at=int(at)))


def stop(task_id: int, now: float | None = None) -> tuple[dict | None, int]:
    """Cancel every pending step. Returns `(task, index of the ending to
    run now)` — the index is -1 when there is none to run (no `ends` step,
    it already ran, nothing before it ran, or it is already being tried and
    this is somebody saying to leave it)."""
    stamp = int(time.time() if now is None else now)
    holder = {"run": -1}

    def change(row):
        steps = row["steps"]
        ran = any(_may_have_run(s) for s in steps if not s.get("ends"))
        for i, step in enumerate(steps):
            if step.get("status") != "pending":
                continue
            if step.get("ends") and ran and not step.get("tries"):
                holder["run"] = i
                continue
            step["status"] = "stopped"
            step["when"] = stamp
        row["stopped_at"] = stamp
    with _LOCK:
        rows = _read()
        for row in rows:
            if row.get("id") != task_id:
                continue
            if row.get("status") not in LIVE:
                return row, -1
            change(row)
            _settle(row)
            _write(rows)
            return row, holder["run"]
    return None, -1


# ---------------------------------------------------------------------------
# Words a person reads
# ---------------------------------------------------------------------------

_VERBS = {"turn_on": "Turn on", "turn_off": "Turn off", "toggle": "Switch",
          "open_valve": "Open", "close_valve": "Close", "open_cover": "Open",
          "close_cover": "Close", "stop_cover": "Stop", "lock": "Lock",
          "start": "Start", "stop": "Stop", "return_to_base": "Send home",
          "set_temperature": "Set the temperature of",
          "set_cover_position": "Set the position of",
          "set_valve_position": "Set the position of",
          "set_hvac_mode": "Set the mode of", "media_pause": "Pause",
          "media_play": "Play", "media_stop": "Stop", "set_value": "Set",
          "select_option": "Set", "set_percentage": "Set the speed of"}


def _spoken(entity_id: str) -> str:
    """An entity with no name, read aloud rather than shown as an id."""
    return str(entity_id).split(".", 1)[-1].replace("_", " ")


def describe_step(step: dict, names: dict | None = None) -> str:
    names = names or {}
    kept = step.get("names") if isinstance(step.get("names"), dict) else {}
    things = [str((names.get(e) or {}).get("name") or kept.get(e)
                  or _spoken(e))
              for e in step.get("entities") or []]
    verb = _VERBS.get(step.get("service"),
                      str(step.get("service") or "").replace("_", " ")
                      .capitalize())
    return f"{verb} {', '.join(things)}".strip()


def _ended_at(row: dict) -> int | None:
    """When a finished one ended: the step that failed for a failure, else
    the last thing that happened. A step nobody ran happened at no time."""
    if row.get("status") in LIVE:
        return None
    failed = row.get("status") == "failed"
    stamps = [int(s.get("when") or 0) for s in row["steps"]
              if s.get("status") == "failed"
              or not failed and (s.get("status") != "skipped"
                                 or s.get("tried_from"))]
    if not failed:
        stamps.append(int(row.get("stopped_at") or 0))
    return (min(stamps, default=0) if failed else max(stamps, default=0)) or None


def summary(row: dict, now: float, names: dict | None = None) -> dict:
    """A task as the panel and Morph draw it, with the time left."""
    pending = [s for s in row["steps"] if s.get("status") == "pending"]
    nxt = min((_next_at(s) for s in pending), default=0)
    last = max((int(s["at"]) for s in row["steps"]), default=0)
    out = {"id": row["id"], "title": row.get("title") or "",
           "said": row.get("said") or "", "status": row.get("status"),
           "created": row.get("created"), "via": row.get("via") or "",
           # Every entity it touches, so a caller that may only hear about
           # some of the house can tell whether this is one of them.
           "entities": sorted({e for s in row["steps"] for e in _reached(s)}),
           "ended_at": _ended_at(row),
           "next_at": nxt or None, "ends_at": last or None,
           "left_s": max(0, int(last - now)) if row.get("status") in LIVE
           else 0,
           "next_in_s": max(0, int(nxt - now)) if nxt else None,
           "can_stop": row.get("status") in LIVE,
           # A step that has not gone through yet and is being tried again.
           "trying": any(s.get("tries") for s in pending),
           "stop_runs": next((describe_step(s, names) for s in pending
                              if s.get("ends") and not s.get("tries")), ""),
           "steps": [{"at": int(s["at"]), "does": describe_step(s, names),
                      "status": s.get("status"),
                      **({"next_try": s["next_try"]} if s.get("next_try")
                         else {}),
                      **({"error": both(s.get("error"), s.get("unsure"))}
                         if s.get("error") or s.get("unsure") else {})}
                     for s in row["steps"]]}
    if row.get("error"):
        out["error"] = row["error"]
    return out


def listing(now: float | None = None, names: dict | None = None) -> dict:
    now = time.time() if now is None else float(now)
    rows = load()
    live = [summary(r, now, names) for r in rows if r.get("status") in LIVE]
    live.sort(key=lambda r: r["next_at"] or 0)
    done = [summary(r, now, names) for r in rows if r.get("status") not in LIVE]
    return {"tasks": live, "finished": done[:10], "max": MAX_LIVE}


def waiting() -> dict:
    """How many are waiting and when the next step is: ⚙'s row."""
    live = [r for r in load() if r.get("status") in LIVE]
    at = [_next_at(s) for r in live for s in r["steps"]
          if s.get("status") == "pending"]
    return {"waiting": len(live), "next_at": min(at, default=None)}


STOP_REQUEST_KIND = "timed"


def morph_payload(now: float | None = None, names: dict | None = None) -> dict:
    """`timed.json` for Morph: what is waiting or running, and how to stop
    one — a request on the finding-request queue, the shape every other
    Morph press already rides."""
    now = time.time() if now is None else float(now)
    tasks = []
    for row in listing(now, names)["tasks"]:
        # Morph counts down from the stamps itself: a file rewritten every
        # second to move a number would be a write nobody needs.
        row = {k: v for k, v in row.items()
               if k not in ("left_s", "next_in_s", "entities", "ended_at")}
        tasks.append({**row, "stop": {"kind": STOP_REQUEST_KIND,
                                      "action": "stop", "id": row["id"]}})
    return {"v": 1, "at": int(now), "tasks": tasks}


__all__ = ["CONTROLLABLE", "LATE_S", "LIVE", "MAX_AFTER_MIN", "MAX_LIVE",
           "MAX_ROWS", "MAX_STEPS", "Refused", "RUNS_OTHER_THINGS", "SCHEMA",
           "STATUSES", "STOP_REQUEST_KIND", "STORE", "SYSTEM", "TIMEOUT_S",
           "add", "after_try", "away", "both", "build", "candidates", "check_step",
           "decide", "describe_step", "did_not_hold", "due", "get", "listing",
           "load", "looked", "looks_due", "mark_step", "morph_payload",
           "once_more", "prompt", "ready", "said", "say_due", "say_later",
           "stop", "summary", "to_say", "try_now", "waiting"]
