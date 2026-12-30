"""What you do by hand, often enough and near enough the same time.

Everything brAIn could say about a house was about something being
*wrong*. A habit is not wrong — somebody walks over and turns the lamp on
at about twenty to seven every weekday, and no check can report that,
because there is nothing to report: the light works, the switch works,
nobody has complained. It is nonetheless the single most useful thing a
house knows about itself, and the only reason it was unsayable is that
nothing was keeping the evidence.

So this is the second deliberate exception to `actions.py` persisting
nothing, and it claims exactly what `override_ledger` claims and no more.
What that rule rejected was the **timeline** — a second copy of the
logbook, tens of thousands of rows a day. What is kept here is only the
changes a *person* caused, which on a real house is tens a day, not
thousands: an automation moving a light is not evidence about a habit,
and a wall switch reaches Core with no context at all and is
`unattributed`, which is a guess this refuses to make.

Five floors, and every one of them answers "would this fire on a house
with no habit in it".

**A count is not evidence without a denominator**, the lesson
`auto.overridden` shipped without. Four times in two months at about six
is a coincidence; four times in five days is a habit. So a routine is a
**share of the days it could have happened on**, and the days it could
have happened on are counted in the same shape the routine claims — a
weekday routine is graded against weekdays.

**A median of scattered times is a confident answer over data that holds
none.** `rhythm.py` had this first and the arithmetic is its, imported
rather than copied: the median is **circular**, because half past
midnight and half past eleven are forty minutes apart and a straight
median of them is noon — the opposite side of the day — and a spread
wider than `MAX_SPREAD_MIN` is not a time, it is "sometime in the
evening".

**A habit has to still be happening.** The ledger keeps two months so a
shape has room to appear, and somebody who moved house in March goes on
having a beautiful March in it. `RECENT_DAYS` gates on the last one.

**Something already doing it is a reason not to offer it.** A second
automation moving the same entity to the same state is not a helpful
duplicate, it is `auto.conflict` written on purpose — so every key an
automation has moved recently is kept too, as one timestamp per key
rather than as rows, and a key it has touched stands down. That is a
boolean's worth of storage for the one question it answers.

**And a proposal nobody asked for costs attention**, so `MAX_ROUTINES`
caps what one pass may offer however many it found. The strongest go
first, and the rest are still in the ledger next time.

Nothing here decides anything — the same split `baselines.py`,
`closures.py` and `thermal.py` keep. It answers "what do you do, when,
and how reliably"; `proposals.py` decides what that is worth offering,
and a person decides whether it is true.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time

import habits

log = logging.getLogger("brain.routines")

STORE = os.environ.get("BRAIN_ROUTINE_LEDGER", "/data/routines.json")

# Long enough for a habit to show, short enough that one somebody
# stopped in the spring is not quoted back at them in the summer. The
# same window `override_ledger` keeps, for the same reason.
KEEP_DAYS = 60.0
# A ledger, not a log.
MAX_ROWS = 6000
# Still happening, not merely well-shaped.
RECENT_DAYS = 10.0

# What it takes to say "you always do this".
MIN_DAYS = 6
MIN_SHARE = 0.6
# Wider than this is not a time of day. `rhythm` uses 90 minutes for a
# whole household waking up; a person reaching for one lamp is tighter
# than that, and a trigger built on a looser number fires at the wrong
# end of an hour.
MAX_SPREAD_MIN = 45.0
# A pass offers a handful. More than this at once is not a house full of
# habits, it is a list nobody reads.
MAX_ROUTINES = 3

# Which domains a time trigger can sensibly act on. This is the one
# guess in the file and it is made where being wrong is cheap: a missed
# habit costs nothing, and a proposal to run somebody's vacuum at 06:40
# because they once did is how the whole tab gets closed.
DOMAINS = ("light", "switch", "fan", "cover", "climate", "media_player",
           "input_boolean", "scene", "humidifier")
# And which states. A light going to `unavailable` is not a habit, and
# an `unknown` is a reading that is not there.
SKIP_STATES = ("unavailable", "unknown", "")


def _key(entity_id: str, state: str) -> str:
    return f"{entity_id}|{state}"


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0] if "." in entity_id else ""


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def load(path: str | None = None) -> dict:
    """`{"rows": [...], "automated": {key: last_ts}}`, however it failed.

    Every way of failing reads as *no evidence*, which costs a habit
    going unnoticed for another pass. The alternative — a half-read
    ledger read as a complete one — would propose a routine off four
    rows and call it a month.
    """
    try:
        with open(path or STORE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"rows": [], "automated": {}}
    if not isinstance(data, dict):
        return {"rows": [], "automated": {}}
    rows = data.get("rows")
    automated = data.get("automated")
    return {
        "rows": [r for r in rows if isinstance(r, dict)]
        if isinstance(rows, list) else [],
        "automated": {str(k): float(v) for k, v in automated.items()
                      if isinstance(v, (int, float))}
        if isinstance(automated, dict) else {},
    }


def save(payload: dict, path: str | None = None) -> None:
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    try:
        atomic_write.write_json(target, {
            "rows": (payload.get("rows") or [])[-MAX_ROWS:],
            "automated": payload.get("automated") or {},
        })
    except OSError as exc:
        log.warning("could not write the routine ledger: %s", exc)


def _row_id(row: dict) -> str:
    """The change, not the offering.

    Checks passes overlap — every six hours over a twenty-six hour
    window — so the same press arrives four or five times, and a ledger
    that appended what it was given would report one habit as five.
    """
    return "{}|{}|{}".format(int(row.get("ts") or 0),
                             row.get("entity_id") or "",
                             row.get("state") or "")


def record(actions: list[dict], now: float | None = None,
           path: str | None = None) -> int:
    """File what this pass saw. Returns how many person-moves were new.

    An automated move is not stored as a row: it is one timestamp per
    key, because the only question asked of it is "does something
    already do this", and keeping the rows would be the timeline this
    module exists to not keep.
    """
    now = time.time() if now is None else now
    payload = load(path)
    rows = payload["rows"]
    automated = payload["automated"]
    seen = {_row_id(r) for r in rows}
    added = 0
    for a in actions or []:
        entity_id = str(a.get("entity_id") or "")
        state = str(a.get("state") or "")
        ts = a.get("ts")
        if not entity_id or not ts or state in SKIP_STATES:
            continue
        if domain_of(entity_id) not in DOMAINS:
            continue
        cause = a.get("cause")
        if cause in ("automation", "script", "scene", "brain"):
            key = _key(entity_id, state)
            automated[key] = max(float(ts), automated.get(key, 0.0))
            continue
        if cause not in ("person", "app_account"):
            # A wall switch and a device's own integration reach Core
            # identically; naming either is a guess, and a habit built
            # on one is a habit brAIn invented.
            continue
        row = {"ts": int(ts), "entity_id": entity_id, "state": state,
               "name": str(a.get("name") or entity_id)}
        if _row_id(row) in seen:
            continue
        seen.add(_row_id(row))
        rows.append(row)
        added += 1

    cutoff = now - KEEP_DAYS * 86400
    rows = [r for r in rows if (r.get("ts") or 0) >= cutoff]
    rows.sort(key=lambda r: r.get("ts") or 0)
    automated = {k: v for k, v in automated.items() if v >= cutoff}
    save({"rows": rows, "automated": automated}, path)
    return added


# ---------------------------------------------------------------------------
# What the ledger is for
# ---------------------------------------------------------------------------

def _in_shape(stamp, shape: str) -> bool:
    """Kept as the name this module has always used. One reading of "is
    this a weekend" lives in `habits.in_shape`, which answers it for a
    date and for a datetime alike."""
    return habits.in_shape(stamp, shape)


def _eligible_days(shape: str, first: float, last: float, tz) -> int:
    """How many days this routine COULD have happened on.

    The denominator, and it is counted in the routine's own shape: a
    weekday habit graded against every day of the window would report
    five days in seven as 71% and refuse a habit that never misses.
    `habits.eligible_days` is the one implementation of it — this stays
    because the name is what this module's tests and prose call it.
    """
    return habits.eligible_days(shape, first, last, tz)


def _floors() -> dict:
    """This module's bar, handed to the one grading.

    The floors stay here because they are this producer's judgement: a
    time trigger is wrong if it fires at the wrong end of an hour, which
    is why `MAX_SPREAD_MIN` is tighter than `rhythm`'s and than
    `manual_ledger`'s. What is shared is the arithmetic, not the bar.
    """
    return {"min_days": MIN_DAYS, "min_share": MIN_SHARE,
            "max_spread_min": MAX_SPREAD_MIN, "recent_days": RECENT_DAYS}


def _as_routine(shape: dict) -> dict:
    """A `habits.Shape` in this module's own vocabulary.

    The wire shape is somebody's — it rides into `proposals.key_for`,
    into `to_config`, into `why_for` and onto a card — so the rename
    happens here rather than anywhere downstream.
    """
    return {"when_days": shape["shape"], "minute": round(shape["median_minute"]),
            "at": shape["at"], "spread_min": shape["spread_min"],
            "days": shape["days"], "eligible_days": shape["eligible_days"],
            "share": shape["share"], "events": shape["stamps"],
            "first": int(shape["first"]), "last": int(shape["last"])}


def _grade(stamps: list, shape: str, tz) -> dict | None:
    """Does this set of presses hold up as a habit of this shape?

    Everything a routine has to clear, in one place, so a shape cannot
    be adopted on one set of floors and reported against another — and
    that place is now `habits.grade`, which `override_ledger` and
    `manual_ledger` ask the same question of with their own floors.
    """
    found = habits.grade([s.timestamp() for s in stamps], tz,
                         shape=shape, **_floors())
    return _as_routine(found) if found else None


def _best_shape(stamps: list, tz) -> dict | None:
    """`every day` only when BOTH halves of the week hold up on their own.

    `habits.best_shape` is the rule and its reasoning; this is the
    adapter, because `mine` spreads the answer onto a row that carries
    this module's own field names.
    """
    found = habits.best_shape([s.timestamp() for s in stamps], tz,
                              **_floors())
    return _as_routine(found) if found else None


def mine(payload: dict | None = None, tz=None, now: float | None = None,
         path: str | None = None,
         protected: list[str] | None = None) -> list[dict]:
    """Every habit the ledger can prove, strongest first and capped.

    Pure over what it is handed: nothing here fetches, writes or
    decides — which is why `protected` arrives as patterns rather than
    being read from the environment here. The caller reads the option;
    this only obeys it.

    A protected entity is dropped at the **producer**, not only at the
    writer. `automation_writer.apply` refuses one too, and has to — it is
    the last gate before `/config` — but a proposal that can only ever be
    refused is a card offering something brAIn will not do, and the first
    press on it is a wasted no.
    """
    payload = load(path) if payload is None else payload
    tz = tz or dt.timezone.utc
    now = time.time() if now is None else now
    rows = payload.get("rows") or []
    automated = payload.get("automated") or {}
    if protected:
        # One implementation of what the pattern means: an exact id, a
        # `domain.*` or a bare `*`, the same three `ha_mcp_server` reads.
        from automation_writer import is_protected  # noqa: PLC0415
        rows = [r for r in rows
                if not is_protected(str(r.get("entity_id") or ""), protected)]

    groups: dict[str, list[dict]] = {}
    for r in rows:
        entity_id = str(r.get("entity_id") or "")
        state = str(r.get("state") or "")
        if not entity_id or not state or not r.get("ts"):
            continue
        groups.setdefault(_key(entity_id, state), []).append(r)

    found = []
    for key, group in groups.items():
        # Something already does this. See the docstring: a second rule
        # moving the same entity to the same state is a conflict on
        # purpose, and this is the one question the automated tally
        # exists to answer.
        if (now - automated.get(key, 0.0)) <= RECENT_DAYS * 86400:
            continue
        last_seen = max(r["ts"] for r in group)
        if (now - last_seen) > RECENT_DAYS * 86400:
            continue
        stamps = [dt.datetime.fromtimestamp(r["ts"], tz) for r in group]
        graded = _best_shape(stamps, tz)
        if not graded:
            continue

        entity_id, state = key.split("|", 1)
        found.append({
            "entity_id": entity_id,
            "state": state,
            "name": group[-1].get("name") or entity_id,
            **graded,
        })

    # Days first, then how reliably: a habit on twenty days beats one on
    # eight however tidy the eight were. Sorted before capping, so a
    # pass takes the same ones every time rather than a set that changes
    # with dictionary order.
    found.sort(key=lambda r: (-r["days"], -r["share"], r["entity_id"]))
    return found[:MAX_ROUTINES]


def progress(payload: dict | None = None, path: str | None = None,
             tz=None, now: float | None = None) -> dict:
    """How many separate days of hand-driven evidence this ledger holds.

    Days, never presses: six presses in one evening is one evening, and
    `MIN_DAYS` is the floor every producer here already carries. The
    override ledger rides in the same answer because the two are one
    question from a person's side — *what do I keep doing myself, and
    what do I keep undoing* — and a tab with one and not the other has a
    half-empty screen it cannot explain.
    """
    import baselines  # noqa: PLC0415 — one staleness floor, one home
    import house  # noqa: PLC0415 — panel-local, one shape and one eta
    import override_ledger  # noqa: PLC0415

    now = time.time() if now is None else now
    tz = tz or dt.timezone.utc
    payload = load(path) if payload is None else payload
    rows = [r for r in (payload.get("rows") or []) if r.get("ts")]
    days = {dt.datetime.fromtimestamp(float(r["ts"]), tz).date() for r in rows}
    newest = max((float(r["ts"]) for r in rows), default=0.0)
    try:
        overrides = override_ledger.times(override_ledger.load())
    except Exception as exc:  # noqa: BLE001 — one number, not the answer
        log.debug("could not read the override ledger: %s", exc)
        overrides = 0
    would = len(mine(payload, tz, now)) if len(days) >= MIN_DAYS else 0
    common = {"unit": "days", "need": MIN_DAYS, "have": len(days),
              "detail": {"presses": len(rows), "would_propose": would,
                         "overrides": overrides},
              "updated_at": int(newest) or None,
              "per_unit_s": 86400.0, "now": now}

    if not rows:
        return house.progress(
            state=house.NOT_STARTED,
            reason="nothing a person did by hand has been filed yet",
            summary=("Nothing filed yet — a habit is something you do "
                     f"yourself on {MIN_DAYS} separate days, and the first "
                     "one has not been recorded."),
            **common)
    if baselines.is_stale({"built_at": newest}, now):
        return house.progress(
            state=house.STALE,
            reason=f"nothing filed since {house.days_ago(newest, now)}",
            summary=(f"Nothing has been filed since "
                     f"{house.days_ago(newest, now)}, so this is what the "
                     "house was doing then."),
            **common)
    if len(days) >= MIN_DAYS:
        said = (f"{house.plural(len(rows), 'press')} over "
                f"{house.plural(len(days), 'day')}")
        said += (f" · {would} worth proposing" if would
                 else " · none of them regular enough to propose yet")
        if overrides:
            said += f" · {house.plural(overrides, 'override')} recorded"
        return house.progress(state=house.READY, summary=said + ".", **common)
    return house.progress(
        state=house.COLLECTING,
        reason=f"{len(days)} of the {MIN_DAYS} separate days a habit needs",
        summary=(f"{house.plural(len(rows), 'press')} on "
                 f"{house.plural(len(days), 'day')} of the {MIN_DAYS} "
                 "separate days a habit needs."),
        **common)


# ---------------------------------------------------------------------------
# What a routine looks like as something you could turn on
# ---------------------------------------------------------------------------

_SERVICE = {
    "on": "turn_on", "off": "turn_off",
    "open": "open_cover", "closed": "close_cover",
    "playing": "media_play", "paused": "media_pause",
}

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]
WEEKENDS = ["sat", "sun"]


def service_for(entity_id: str, state: str) -> str | None:
    """The call that produces this state, or `None` when there isn't one.

    Deliberately a short table rather than a rule. A `climate` entity's
    state is its hvac mode and `scene` has no off — a routine whose
    action cannot be named is not proposed, because a proposal whose
    automation does not run is worse than no proposal.
    """
    domain = domain_of(entity_id)
    verb = _SERVICE.get(state)
    if not verb:
        return None
    if domain == "cover" and state in ("open", "closed"):
        return f"cover.{verb}"
    if domain == "media_player" and state in ("playing", "paused"):
        return f"media_player.{verb}"
    if state in ("on", "off") and domain in (
            "light", "switch", "fan", "input_boolean", "humidifier"):
        return f"{domain}.{verb}"
    return None


# A measured median lands on a minute; a habit does not. Rounding to
# five does two things at once: it reads like a time somebody would have
# chosen, and it stops a median that wandered by a minute from producing
# a config `proposals.key_for` hashes differently — which would offer
# again, at 18:41, the change that was declined at 18:40.
TRIGGER_GRAIN_MIN = 5


def trigger_minute(routine: dict) -> int:
    raw = int(routine.get("minute") or 0) % 1440
    # Never up to midnight: 00:00 is the next day, and a weekday rule for
    # 23:58 would run on Sunday night and not on Friday.
    return min(int(round(raw / TRIGGER_GRAIN_MIN)) * TRIGGER_GRAIN_MIN,
               1440 - TRIGGER_GRAIN_MIN)


def to_config(routine: dict) -> dict | None:
    """The automation, in Home Assistant's own words.

    A time trigger, because that is what the evidence supports: the
    ledger knows *when* and does not know what else was true, and a
    trigger inventing a condition it never measured would be brAIn
    guessing in the one place a person cannot check.
    """
    service = service_for(routine.get("entity_id") or "",
                          routine.get("state") or "")
    if not service:
        return None
    minute = trigger_minute(routine)
    # No `alias`. `proposals.key_for` hashes the config, so anything in
    # it that can move without the change moving re-offers a proposal
    # somebody has already declined — and a title carries both the
    # entity's name, which a rename moves, and the time, which the
    # median moves by a minute. What is left is the change itself.
    config = {
        "triggers": [{"trigger": "time",
                      "at": f"{minute // 60:02d}:{minute % 60:02d}:00"}],
        "actions": [{"service": service,
                     "target": {"entity_id": routine["entity_id"]}}],
        "mode": "single",
    }
    shape = routine.get("when_days")
    if shape == "weekdays":
        config["conditions"] = [{"condition": "time", "weekday": WEEKDAYS}]
    elif shape == "weekends":
        config["conditions"] = [{"condition": "time", "weekday": WEEKENDS}]
    return config


def title_for(routine: dict) -> str:
    verb = {"on": "on", "off": "off"}.get(routine.get("state") or "")
    name = routine.get("name") or routine.get("entity_id") or "something"
    when = {"weekdays": "on weekdays",
            "weekends": "at weekends"}.get(routine.get("when_days") or "",
                                           "every day")
    action = f"Turn {name} {verb}" if verb else \
        f"Set {name} to {routine.get('state')}"
    minute = trigger_minute(routine)
    return "{} at {:02d}:{:02d} {}".format(
        action, minute // 60, minute % 60, when)


def why_for(routine: dict) -> str:
    """The evidence, as the numbers rather than as a claim about them."""
    unit = {"weekdays": "weekdays", "weekends": "weekend days"}.get(
        routine.get("when_days") or "", "days")
    return (
        "You have done this yourself on {days} of the last {eligible} {unit}, "
        "at {at} give or take {spread} minutes. Nothing in Home Assistant "
        "does it for you.".format(
            days=routine.get("days"), eligible=routine.get("eligible_days"),
            unit=unit, at=routine.get("at"),
            spread=int(round(float(routine.get("spread_min") or 0))))
    )


def as_proposal(routine: dict) -> dict | None:
    """A routine as `proposals.add` takes one, or `None` if it cannot be."""
    config = to_config(routine)
    if not config:
        return None
    return {
        "kind": "automation",
        "title": title_for(routine),
        "why": why_for(routine),
        "source": "routine",
        "config": config,
    }


# ---------------------------------------------------------------------------
# A habit that belongs in a routine the house already runs (#1907)
# ---------------------------------------------------------------------------

# Joining a routine is a smaller claim than writing a new one: the
# automation already fires at that time on the days its own conditions
# allow, and the household chose that moment when they wrote it. So the
# bar is the week the owner named — four of the last seven days — rather
# than `MIN_DAYS` separate days over two months, with the same spread floor
# (a habit scattered over an hour is not "at" anything).
JOIN_WINDOW_DAYS = 7
JOIN_MIN_DAYS = 4
# How far from the habit's time an automation's own time trigger may be
# and still be the routine it belongs in.
JOIN_NEAR_MIN = 30
JOIN_SOURCE = "routine_join"
MAX_JOINS = 3


def _times_of(trigger: dict) -> list[int]:
    """The clock minutes a time trigger fires at; [] for anything else.

    Only a literal `HH:MM[:SS]` counts: a time read off an input_datetime
    or a sensor is a time brAIn cannot see today, and matching a habit to
    it would be a guess."""
    if not isinstance(trigger, dict):
        return []
    kind = trigger.get("trigger") or trigger.get("platform")
    if kind != "time":
        return []
    out = []
    for at in (trigger.get("at") if isinstance(trigger.get("at"), list)
               else [trigger.get("at")]):
        parts = str(at or "").split(":")
        if len(parts) in (2, 3) and all(p.isdigit() for p in parts):
            h, m = int(parts[0]), int(parts[1])
            if 0 <= h < 24 and 0 <= m < 60:
                out.append(h * 60 + m)
    return out


def _gap(a: int, b: int) -> int:
    d = abs(a - b) % 1440
    return min(d, 1440 - d)


def _mentions(config, entity_id: str) -> bool:
    """Whether a config already names the entity anywhere — an action, a
    condition or a trigger. One that does is not missing it."""
    return entity_id in json.dumps(config, ensure_ascii=False)


def _actions_key(config: dict) -> str:
    return "actions" if "actions" in config or "action" not in config \
        else "action"


def with_action(config: dict, service: str, entity_id: str) -> dict:
    """The automation with one step added at the end, in its own dialect.

    Everything else is the entry exactly as it is: `automation_writer`
    splices the entry back in place, so a re-serialised whole is the one
    thing this must not be."""
    out = json.loads(json.dumps(config))
    key = _actions_key(out)
    steps = out.get(key)
    steps = list(steps) if isinstance(steps, list) else \
        ([steps] if isinstance(steps, dict) else [])
    old_style = any(isinstance(s, dict) and "service" in s for s in steps)
    step = {("service" if old_style else "action"): service,
            "target": {"entity_id": entity_id}}
    out[key] = steps + [step]
    return out


def mine_week(payload: dict | None = None, tz=None, now: float | None = None,
              path: str | None = None,
              protected: list[str] | None = None) -> list[dict]:
    """Every hand-made change on `JOIN_MIN_DAYS` of the last
    `JOIN_WINDOW_DAYS`, at about the same time. Pure, like `mine`."""
    payload = load(path) if payload is None else payload
    tz = tz or dt.timezone.utc
    now = time.time() if now is None else now
    since = now - JOIN_WINDOW_DAYS * 86400
    automated = payload.get("automated") or {}
    rows = [r for r in payload.get("rows") or []
            if float(r.get("ts") or 0) >= since]
    if protected:
        from automation_writer import is_protected  # noqa: PLC0415
        rows = [r for r in rows
                if not is_protected(str(r.get("entity_id") or ""), protected)]
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("entity_id") and r.get("state"):
            groups.setdefault(_key(r["entity_id"], r["state"]), []).append(r)
    found = []
    for key, group in groups.items():
        if (now - automated.get(key, 0.0)) <= RECENT_DAYS * 86400:
            continue                     # something already does this
        graded = habits.grade([float(r["ts"]) for r in group], tz, now,
                              min_days=JOIN_MIN_DAYS,
                              max_spread_min=MAX_SPREAD_MIN)
        if not graded:
            continue
        entity_id, state = key.split("|", 1)
        found.append({"entity_id": entity_id, "state": state,
                      "name": group[-1].get("name") or entity_id,
                      "minute": round(graded["median_minute"]) % 1440,
                      "at": graded["at"], "days": graded["days"],
                      "window_days": JOIN_WINDOW_DAYS,
                      "spread_min": graded["spread_min"]})
    found.sort(key=lambda r: (-r["days"], r["entity_id"]))
    return found


def joins(snap: dict, payload: dict | None = None, tz=None,
          now: float | None = None,
          protected: list[str] | None = None) -> list[dict]:
    """Each week-long habit as an edit of the routine already running then.

    The routine is an automation in `automations.yaml` with an id (the
    accept path addresses it by id), a literal time trigger within
    `JOIN_NEAR_MIN` of the habit, and no mention of the entity yet; the
    nearest wins. A protected entity or automation is never offered (the
    writer refuses one too). Each answer is a proposal object ready for
    `proposals.add`, carrying `edits`, exactly as `conditions.build`'s do.
    """
    import automation_writer  # noqa: PLC0415 — the protected question
    import conditions  # noqa: PLC0415 — one index of the file's entries
    from checks._util import House  # noqa: PLC0415

    house = House(snap)
    if house.snap.get("automations") is None:
        return []                        # automations.yaml could not be read
    index = conditions.index_automations(house)
    patterns = list(protected or [])
    out: list[dict] = []
    for habit in mine_week(payload, tz, now, None, patterns):
        service = service_for(habit["entity_id"], habit["state"])
        if not service:
            continue
        best = None
        for entity, entry in index.items():
            if not entry["id"] or _mentions(entry["config"],
                                            habit["entity_id"]):
                continue
            if patterns and automation_writer.is_protected(entity, patterns):
                continue
            triggers = entry["config"].get("triggers") \
                or entry["config"].get("trigger") or []
            triggers = triggers if isinstance(triggers, list) else [triggers]
            gaps = [_gap(m, habit["minute"]) for t in triggers
                    for m in _times_of(t)]
            if gaps and min(gaps) <= JOIN_NEAR_MIN and (
                    best is None or min(gaps) < best[0]):
                best = (min(gaps), entity, entry)
        if best is None:
            continue
        _gap_min, entity, entry = best
        config = with_action(entry["config"], service, habit["entity_id"])
        if automation_writer._protected_refusal(config, patterns,
                                                before=entry["config"]):
            continue
        alias = entry["alias"]
        verb = {"on": "on", "off": "off"}.get(habit["state"], habit["state"])
        out.append({
            "kind": "automation",
            "source": JOIN_SOURCE,
            "title": f"Turn {habit['name']} {verb} with “{alias}”",
            "why": (f"You turned {habit['name']} {verb} yourself on "
                    f"{habit['days']} of the last {habit['window_days']} "
                    f"days, at about {habit['at']} give or take "
                    f"{int(round(float(habit['spread_min'])))} minutes. "
                    f"“{alias}” already runs then, so this adds it as the "
                    "routine's last step."),
            "config": config,
            "edits": entry["id"],
            "automation": {"entity_id": entity, "alias": alias,
                           "id": entry["id"]},
            "before_config": entry["config"],
            "adds": {"service": service, "entity_id": habit["entity_id"]},
            "habit": {k: habit[k] for k in ("entity_id", "state", "at",
                                             "days", "window_days")},
        })
        if len(out) >= MAX_JOINS:
            break
    return out


__all__ = [
    "JOIN_MIN_DAYS", "JOIN_NEAR_MIN", "JOIN_SOURCE", "JOIN_WINDOW_DAYS",
    "joins", "mine_week", "with_action",
    "DOMAINS", "KEEP_DAYS", "MAX_ROUTINES", "MAX_ROWS", "MAX_SPREAD_MIN",
    "MIN_DAYS", "MIN_SHARE", "RECENT_DAYS", "STORE", "as_proposal",
    "domain_of", "load", "mine", "progress", "record", "save", "service_for",
    "title_for", "to_config", "trigger_minute", "why_for",
]
