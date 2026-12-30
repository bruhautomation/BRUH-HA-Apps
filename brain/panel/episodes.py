"""What HAPPENED, rather than every time a value changed.

The Activity tab was a logbook with a cause bolted on: one row per state
change, newest first, filtered by who did it. That is Home Assistant's own
logbook with an extra column, and on a real house it is hundreds of rows an
hour of `sensor.something → 21.4` — which is why it was reported as having
"basically zero utility in its current form".

Nobody thinks in state changes. A person thinks in EPISODES: the TV was on
in the lounge from eight until eleven; somebody got home at 17:40; the
bedroom heating ran from six until half past seven; the front camera saw
something four times between two and three. Every one of those sentences is
derivable from the logbook this module is already handed, and not one of
them was on any screen — in brAIn or in Home Assistant.

Five rules.

**A reading is not an event.** A numeric sensor reporting every thirty
seconds is most of a house's logbook and none of it is something that
happened. Those domains are dropped whole and **counted**, because a list
that silently discards most of its input is one nobody can trust: the tab
says how much it left out and why.

**An episode is a run, and a gap only ends one that had already stopped.**
Two rules and the second is the one a first cut gets wrong. A change
arriving within the subject's own gap extends the episode — a light flicked
twice in a minute was one press too many, a motion sensor is a burst and
never a row each, and the numbers differ per subject because the things
genuinely happen on different scales. But a change arriving after ANY gap
still extends an episode whose last state was **active**, because the thing
did not stop: a television playing at eight and switched off at eleven is
one programme of three hours, and a gap rule alone files the `off` as a
fresh episode of *off* — which is how a first cut reported "Lounge TV, off,
0 seconds" under a heading about what played. That is `appliances.py`'s
"below the threshold is not finished" on a timeline, with the half that
says what finishing looks like.

**The sort is by subject, not by cause.** "Who did it" is a debugging
question and it was the only filter this tab had. What a person asks is
*what happened with the heating today*, so the sections are the kinds of
thing a house is made of, each with its own vocabulary — and a section with
nothing in it is not rendered, because an empty heading is a house with a
problem it does not have.

**Nothing here asks a model.** It is arithmetic over one fetch, so it costs
a tab visit rather than a Claude run:
a model call made to decide whether to make a model call is the one design
that cannot pay. What a model is for is the paragraph, and that is a press.

**And nothing here decides anything.** It groups and it ranks; whether an
episode is worth worrying about is the checks' job and the analyst's, the
same split `baselines.py` and `closures.py` keep.

Three corrections the logbook needs before it can be read as a house,
each found on a real one.

**A row that says "since" has to agree with the house now.** The logbook
drops some transitions — a climate entity going unavailable across a
restart is the one that was caught — so the last change it holds can be
seventeen hours stale while the entity has been unavailable since the
morning. ``live`` is one `/states` read: when the entity is no longer in
the state its newest episode ends in, that episode ends where the live
`last_changed` says, and the state it is really in becomes an episode of
its own. A row reading "heat_cool since 20:36" about a thermostat that
has not answered since 11:11 is the reading nothing could correct.

**Home Assistant restarting is an event, and it explains the minute after
it.** Core's start and stop carry no entity, so the miner drops them; they
are passed in as ``lifecycle`` and become one row, and every row nothing
caused that began around it is marked as having begun around it. Core also
logs every device again as it comes back, in the state it already had:
that is no change of the device's, so it is counted on the restart's row
and is never a row of its own (`_read_restarts`).

**Forty things changing in the same second is one thing happening.** An
integration reload moves every entity it owns at once, and listing them
is a page of one fact. Changes nothing caused, to one state, in one
second, across ``MASS_MIN`` or more entities are one row that names the
integration when the registry says they share one. And a
`device_tracker` is a person only where nothing better is — a house with
`person.*` entities has its people in those, and a router's tracker for a
smart plug was never anybody.
"""
from __future__ import annotations

import media_rows
import numfmt
import prompt_kit
import reconnects
from episode_words import (EVENT_WORDS, PASSING, ROLE_BY_DOMAIN, _norm, _plain,
                           _settled, device_kind, domain_of, leads, lines,
                           said_words, state_said, with_kind)

# Domains whose changes are READINGS. A house publishes tens of thousands
# of these a day and none of them is an event: dropping them is the single
# biggest thing that turns a logbook into a list of what happened. They are
# counted rather than silently discarded, because a tab that shows 40 of
# 4,000 rows without saying so is one people stop believing.
#
# `button`, `input_button` and `event` are here for a different reason: they
# are stateless, so what the logbook calls their "state" is a timestamp, and
# a row reading `Doorbell → 2026-09-15T20:14:03` is noise wearing an event's
# clothes. The press itself reaches this tab through whatever it changed.
READINGS = frozenset({
    "sensor", "number", "input_number", "counter", "weather", "air_quality",
    "update", "button", "input_button", "event", "image", "todo",
    "stt", "tts", "conversation", "text", "input_text",
    "date", "datetime", "time", "input_datetime",
})

# The device classes that say what a `binary_sensor` or a `cover` IS.
# Borrowed from `closures.py` rather than re-derived — a door that this tab
# files under Motion and `evening.left_open` files under Doors is one house
# with two answers — but kept as its own names because this asks a wider
# question than "can it be left open".
DOOR_CLASSES = frozenset({"door", "garage_door", "window", "opening"})
COVER_CLASSES = frozenset({
    "door", "garage", "window", "gate", "awning", "shutter", "blind",
    "curtain", "damper", "shade",
})
MOTION_CLASSES = frozenset({
    "motion", "occupancy", "presence", "moving", "vibration", "sound",
})
# A leak, smoke or CO sensor is not "security" in the burglar sense and it
# belongs in the same section as the locks for the reason a person would put
# it there: these are the rows you look at first, and they are the rows that
# are about the house being safe rather than about it being used. `problem`
# is a floor for what may be ignored (`stop_watching`, `card_ends`), and not a
# heading: Home Assistant uses it for any fault, so `subject_for` files it
# under Device problems.
SAFETY_CLASSES = frozenset({
    "smoke", "gas", "carbon_monoxide", "moisture", "safety", "problem",
    "tamper", "heat", "cold",
})

# Each section: the id, what it is called, the sentence that says what is in
# it, the pause that ends an episode of it, and what one of its rows is
# ABOUT. The order is the order they are read in, and it is a judgement:
# what a person checks first is whether the house is safe and who is in it,
# and what they scroll past is a lamp.
#
# `reads` is the half a renderer would otherwise have to guess. A media
# episode is a SPAN ("3h 12m"), a motion episode is a COUNT ("seen 9
# times" — a momentary sensor's span is an artefact of when it last
# happened to fire), and a person's is a MOMENT ("out at 08:15"): three
# different sentences about the same shape of record, decided here so the
# panel cannot invent a fourth.
SUBJECTS: tuple[dict, ...] = (
    {"id": "security", "label": "Locks & safety", "gap_s": 300.0,
     "reads": "span",
     "blurb": "Locks, alarms, and the sensors that are about the house "
              "being safe rather than about it being used."},
    {"id": "people", "label": "People", "gap_s": 300.0,
     "reads": "moment",
     "blurb": "Who came and went. A tracker flapping at the edge of the "
              "wifi collapses into one row rather than twenty."},
    {"id": "climate", "label": "Heating & cooling", "gap_s": 1800.0,
     "reads": "span",
     "blurb": "What each room was asked to be, and when it was asked."},
    {"id": "openings", "label": "Doors, windows & blinds", "gap_s": 120.0,
     "reads": "span",
     "blurb": "What was opened, how often and for how long."},
    {"id": "media", "label": "Media", "gap_s": 1800.0,
     "reads": "span",
     "blurb": "What played, where, and for how long. A pause for an ad "
              "break is not the end of a programme."},
    {"id": "motion", "label": "Cameras & motion", "gap_s": 900.0,
     "reads": "count",
     "blurb": "Counted rather than listed: a hall sensor tripping nine "
              "times in an evening is one row that says nine."},
    {"id": "lights", "label": "Lights & switches", "gap_s": 900.0,
     "reads": "span",
     "blurb": "The bulk of what a house does, grouped so it can be read."},
    {"id": "faults", "label": "Device problems", "gap_s": 300.0,
     "reads": "span",
     "blurb": "Faults that appliances, apps and other devices reported "
              "about themselves."},
    {"id": "other", "label": "Everything else", "gap_s": 900.0,
     "reads": "span",
     "blurb": "Scripts, scenes, helpers, appliances such as a robot "
              "vacuum, and anything whose kind this "
              "could not tell — never guessed into a section it might "
              "not belong in."},
    # Last: the tab opens on what people and automations did (#1121). A
    # restart used to head the day as "Scene 1 and 79 others unavailable",
    # two minutes of the house's plumbing above everything anybody did; it
    # is one folded row now (`_fold_dropouts`), and it is read after the
    # house, not before it. No entity is ever grouped by this gap — its
    # rows are built whole by `restart_episodes` and `_mass_changes` — but
    # every subject carries one.
    {"id": "system", "label": "Home Assistant", "gap_s": 60.0,
     "reads": "span",
     "blurb": "Home Assistant itself stopping and starting, and anything "
              "that moved a whole integration's devices at once."},
)

SUBJECT_IDS = tuple(s["id"] for s in SUBJECTS)
_BY_ID = {s["id"]: s for s in SUBJECTS}
_ORDER = {s["id"]: i for i, s in enumerate(SUBJECTS)}

# What one episode keeps of the changes inside it. A media player that
# changed forty times in three hours is one row and a number, and the tail
# is what the detail shows when somebody opens it.
MAX_STATES = 12
# Per section, so one busy domain cannot push every other section off the
# screen. The count is of everything, so a capped section says what it is
# not showing — the memory queue's rule.
MAX_ROWS = 40

# A state that reads as "this is doing something", per domain. It is what
# lets a row say "on for 3h 12m" rather than "4 changes": an episode that
# ENDS in an active state is still going, and one that ends inactive has a
# duration that means something.
ACTIVE_STATES = frozenset({
    "on", "open", "opening", "home", "playing", "heat", "cool", "heat_cool",
    "auto", "dry", "fan_only", "cleaning", "unlocked", "triggered",
    "recording", "streaming", "detected", "active", "running",
})


def _name_rows(episodes: list[dict], classes: dict[str, str]) -> None:
    """Each row's `called`: the name a person reads, saying what kind of
    thing it is, and never the same as a different entity's in the same
    section (#2079). Tried in order until a section's names are apart: the
    name with its kind; the entity's whole name with its kind; that with
    the domain's role ("sensor"); then a number, so two entities never read
    as one."""
    for ep in episodes:
        eid = ep.get("entity_id")
        if not eid or ep.get("kind") in ("restart", "mass"):
            continue
        kind = device_kind(eid, classes.get(eid, ""))
        ep["called"] = with_kind(ep.get("called") or ep.get("name") or eid, kind)
    by_section: dict[tuple[str, str], set[str]] = {}
    for ep in episodes:
        if ep.get("called"):
            by_section.setdefault((ep["subject"], ep["called"].casefold()),
                                  set()).add(ep["entity_id"])
    for (subject, _), ents in by_section.items():
        if len(ents) < 2:
            continue
        rows = [ep for ep in episodes if ep.get("entity_id") in ents
                and ep.get("subject") == subject and ep.get("called")]
        tries = [
            lambda ep: with_kind(ep.get("name") or ep["entity_id"],
                                 device_kind(ep["entity_id"],
                                             classes.get(ep["entity_id"], ""))),
            lambda ep: with_kind(
                with_kind(ep.get("name") or ep["entity_id"],
                          device_kind(ep["entity_id"],
                                      classes.get(ep["entity_id"], ""))),
                ROLE_BY_DOMAIN.get(domain_of(ep["entity_id"]), "")),
        ]
        for attempt in tries:
            names = {e: attempt(next(r for r in rows if r["entity_id"] == e))
                     for e in ents}
            if len({n.casefold() for n in names.values()}) == len(ents):
                for ep in rows:
                    ep["called"] = names[ep["entity_id"]]
                break
        else:
            for i, e in enumerate(sorted(ents), 1):
                for ep in rows:
                    if ep["entity_id"] == e:
                        ep["called"] = f"{ep['called']} ({i})"


def subject_for(entity_id: str, device_class: str = "") -> str:
    """Which section this entity belongs in.

    Domain first and the device class only where the domain genuinely
    cannot answer, which is `binary_sensor` and `cover`: a `binary_sensor`
    with no class is a door, a motion sensor, a leak detector or a plug's
    own power flag, and naming one is a guess. So an unclassed one goes to
    **other** rather than to the section it is most likely to be in —
    `closures.is_closure`'s rule, and for its reason: the cost of being
    wrong here is the front door filed under Motion.
    """
    domain = domain_of(entity_id)
    klass = str(device_class or "").strip().lower()
    if domain in ("person", "device_tracker"):
        return "people"
    if domain in ("climate", "water_heater", "humidifier"):
        return "climate"
    if domain == "media_player":
        return "media"
    if domain in ("lock", "alarm_control_panel", "siren"):
        return "security"
    if domain == "camera":
        return "motion"
    if domain == "cover":
        # An unclassed cover is still a thing that opens — that is what the
        # domain means, which is why this one may fall through where a
        # binary_sensor may not.
        return "openings" if (klass in COVER_CLASSES or not klass) else "other"
    if domain == "valve":
        return "openings"
    if domain == "binary_sensor":
        if klass in DOOR_CLASSES:
            return "openings"
        if klass in MOTION_CLASSES:
            return "motion"
        if klass == "problem":
            return "faults"
        if klass in SAFETY_CLASSES:
            return "security"
        return "other"
    if domain in ("light", "switch", "fan", "input_boolean", "remote"):
        return "lights"
    return "other"


# What makes a device an appliance, whatever else is on it: a dehumidifier
# with a leak sensor or a robot vacuum with a child lock is still one.
APPLIANCES = frozenset({"vacuum", "lawn_mower", "media_player", "climate",
                        "water_heater", "humidifier", "fan"})


def _safety_devices(devices: dict[str, str] | None,
                    classes: dict[str, str]) -> set[str]:
    """The devices that are there for the house's safety: a lock, an alarm, a
    siren, or one with a leak, smoke, gas, tamper or safety sensor. A fault
    one of these reports about itself is read under Locks & safety, and any
    other device's under Device problems."""
    safe: set[str] = set()
    appliances: set[str] = set()
    for eid, dev in (devices or {}).items():
        if domain_of(eid) in APPLIANCES:
            appliances.add(dev)
        elif subject_for(eid, classes.get(eid, "")) == "security":
            safe.add(dev)
    return safe - appliances


def is_reading(entity_id: str) -> bool:
    """A change nobody would call an event."""
    return domain_of(entity_id) in READINGS


def _active(state: str) -> bool:
    return str(state or "").strip().lower() in ACTIVE_STATES


# How many entities moving to one state in one second, with nothing to
# say what moved them, is an integration doing it rather than a house. A
# scene that turns six lights on carries the scene as its cause and is
# never collapsed — only the changes nothing claims are.
MASS_MIN = 6
# A reload that takes everything unavailable and brings it back a few
# seconds later is one thing that happened, so a second burst over mostly
# the same entities within this long joins the first.
MASS_JOIN_S = 300.0
# How many of a collapsed row's entities it carries, for the detail.
MASS_KEEP = 40
# A stop and the start after it are one restart while they are this close.
RESTART_PAIR_S = 3600.0
# What "around a restart" means for a row nothing caused: a minute before
# the stop (the shutdown takes entities with it) to ten minutes after the
# start (an integration that is slow to set up comes back late).
RESTART_BEFORE_S = 60.0
RESTART_AFTER_S = 600.0
# After a power cut no stop is on record, and Core sets its devices up before
# it logs that it started: how long before that line they may be back.
RESTART_SETUP_S = 300.0
# The sections the house's doors, locks, alarms and faults are read from, and
# what one of theirs reads when it is shut or well. With nothing known from
# before a restart, only these are taken to be as they were: anything else may
# be a door that is open, and that is never left out on a guess.
GUARDED = frozenset({"security", "openings", "faults"})
SHUT_STATES = frozenset({"closed", "off", "locked"})

# What an integration is called when a collapsed row names it. Anything
# not here is its domain with the underscores taken out, which is right
# for most of them and only wrong in its capitals.
INTEGRATION_NAMES = {
    "unifi": "UniFi", "zha": "ZHA", "mqtt": "MQTT", "zwave_js": "Z-Wave",
    "esphome": "ESPHome", "homekit_controller": "HomeKit", "hue": "Hue",
    "tplink": "TP-Link", "shelly": "Shelly", "tuya": "Tuya",
    "wled": "WLED", "lifx": "LIFX", "sonos": "Sonos", "cast": "Google Cast",
    "unifiprotect": "UniFi Protect", "onvif": "ONVIF", "nmap_tracker": "Nmap", "ping": "Ping", "bluetooth_le_tracker":
    "Bluetooth LE", "mobile_app": "Mobile App", "matter": "Matter",
    "webostv": "LG webOS", "samsungtv": "Samsung TV", "androidtv": "Android TV",
    "androidtv_remote": "Android TV", "apple_tv": "Apple TV",
    "dlna_dmr": "DLNA", "braviatv": "Sony Bravia",
}


def integration_name(platform: str) -> str:
    p = str(platform or "").strip()
    if not p:
        return ""
    return INTEGRATION_NAMES.get(p, p.replace("_", " ").title())


def group(actions: list[dict], classes: dict[str, str] | None = None,
          now: float | None = None, *,
          live: dict[str, dict] | None = None,
          people_trackers: set[str] | frozenset[str] | None = None,
          platforms: dict[str, str] | None = None,
          lifecycle: list[dict] | None = None,
          own_names: dict[str, str] | None = None,
          devices: dict[str, str] | None = None,
          before: dict[str, str] | None = None,
          players: dict[str, dict] | None = None,
          start: float | None = None) -> dict:
    """Mined actions, oldest first, as episodes.

    Returns ``{"episodes": [...], "dropped": n, "kinds": {id: count}}`` —
    `dropped` being the readings, which is a number the tab has to be able
    to show: a list quietly hiding nine tenths of its input is the thing
    this is replacing.

    Pure, and deliberately over what it is handed rather than what it could
    fetch: the same list feeds `find_overrides` and the counts in the same
    request, and a second pass over the same window is two chances to
    disagree about it. The keyword arguments are the three corrections the
    module docstring describes, each optional so a caller without them gets
    exactly the grouping it had:

    * ``live`` — ``{entity_id: {"state", "last_changed"}}`` from `/states`;
    * ``people_trackers`` — the `device_tracker` ids that may stand for a
      person (a phone's GPS tracker), or None for "not known";
    * ``platforms`` — ``{entity_id: integration}`` to name a collapsed row;
    * ``lifecycle`` — `actions.lifecycle`'s starts and stops;
    * ``own_names`` — ``{entity_id: its own name under its device}``, for
      a `problem` sensor's words (`said_words`);
    * ``devices`` — ``{entity_id: device id}``, so a lock's or an alarm's
      own fault is read with it (`_safety_devices`);
    * ``before`` — ``{entity_id: its state as the window opened}``, for the
      ones `unknown_before` names;
    * ``players`` and ``start`` — which media players are one device
      (`media_rows.same_player`), and when the window opened.
    """
    classes = classes or {}
    dropped = 0
    rows: list[dict] = []
    for a in actions or []:
        entity_id = str(a.get("entity_id") or "")
        if not entity_id:
            continue
        if is_reading(entity_id):
            dropped += 1
            continue
        rows.append(a)
    rows = _with_returns(rows, live)

    # A house with `person.*` entities has its people in those; a tracker
    # there is a phone or, far more often, a router's view of a plug.
    has_person = any(domain_of(a["entity_id"]) == "person" for a in rows) or \
        any(domain_of(e) == "person" for e in (live or {}))

    safety = _safety_devices(devices, classes)

    def subject_of(entity_id: str) -> str:
        subject = subject_for(entity_id, classes.get(entity_id, ""))
        if subject == "faults" and (devices or {}).get(entity_id) in safety:
            return "security"
        if subject == "people" and domain_of(entity_id) == "device_tracker":
            if has_person or (people_trackers is not None
                              and entity_id not in people_trackers):
                return "other"
        return subject

    restarts = restart_episodes(lifecycle or [])
    unseen = _unseen(rows, restarts)

    def opening(eid: str) -> bool:
        return subject_of(eid) == "openings"

    def contact(eid: str) -> bool:
        return (domain_of(eid) == "binary_sensor"
                or classes.get(eid) in CYCLE_CLASSES["cover"])

    passed, reads = reconnects.settled_back(
        rows, before, opening, DROPOUT_STATES, contact,
        lambda eid: (devices or {}).get(eid) or eid)
    seen = _read_restarts([a for a in rows if id(a) not in passed], restarts,
                          before, classes)
    back = reconnects.events(seen["rows"], seen["changed"], seen["over"],
                             opening, _active, DROPOUT_STATES)
    # Coming back long after it went is no burst of its own beside that one.
    late = {id(a) for gone, a in back
            if float(a["ts"]) - float(gone[0]["ts"]) > MASS_JOIN_S}
    out, burst = _mass_changes([a for a in seen["rows"] if id(a) not in late],
                               platforms or {}, seen["moved"],
                               lambda eid: subject_of(eid) in GUARDED)

    def source_of(a: dict) -> str:
        return integration_name((platforms or {}).get(str(a["entity_id"]), ""))

    def called(a: dict) -> str:
        eid = str(a["entity_id"])
        return with_kind(str(a.get("name") or eid),
                         device_kind(eid, classes.get(eid, "")))

    quiet: set[int] = set()
    alone = {id(x["back"]) for x in reads if x["alone"]}
    for gone, a in back:
        left = [x for x in (*gone, a) if id(x) not in burst]
        quiet.update(map(id, left))
        if left and id(a) not in alone:
            out.append(reconnects.row(gone, a, len(left), source_of(a),
                                      called(a)))
    for a in seen["rows"]:
        if id(a) in seen["over"] and id(a) not in burst:
            seen["out"][seen["over"][id(a)]] += 1
    media = media_rows.Media(players, devices, before, live, start)
    rows = media.fold(_outside(
        [a for a in seen["rows"] if id(a) not in seen["over"]
         and id(a) not in quiet], burst))
    # Each of a player's own changes is one: none is a device coming back.
    seen["changed"].update(id(a) for told in media.told.values() for a in told)

    # entity id -> the episode still open for it. An episode closes when
    # the next change to that entity is further away than its subject's own
    # gap, which is why this is keyed per entity rather than per subject.
    current: dict[str, dict] = {}
    for a in rows:
        entity_id = str(a["entity_id"])
        subject = subject_of(entity_id)
        gap = _BY_ID[subject]["gap_s"]
        ts = float(a.get("ts") or 0)
        state = str(a.get("state") or "")
        ep = current.get(entity_id)
        if ep is not None and (
                _active(ep["last"]) or _norm(ep["last"]) in leads(entity_id)
                or ts - ep["ended"] <= gap):
            # Either it never stopped (a gate still closing has not), or this
            # is close enough to be the same burst. See the module docstring:
            # the first half is what makes an `off` three hours later the END
            # of the programme rather than an episode of its own.
            _extend(ep, a, ts, state)
            ep["_changed"] = ep["_changed"] or id(a) in seen["changed"]
            continue
        if ep is not None:
            out.append(ep)
        ep = {
            "subject": subject,
            "entity_id": entity_id,
            "name": str(a.get("name") or entity_id),
            "started": ts,
            "ended": ts,
            "count": 1,
            "first": state,
            "last": state,
            "states": [{"ts": ts, "state": state,
                        "cause": a.get("cause") or "unattributed",
                        "by_name": str(a.get("by_name") or "")}],
            "causes": {},
            "cause": "",
            "by_name": "",
            "_changed": id(a) in seen["changed"],
        }
        _credit(ep, a)
        current[entity_id] = ep
    newest = list(current.values())
    out.extend(newest)
    for ep in out:
        if ep.get("kind") != "mass":
            _settle(ep, now)
    out.extend(_agree_with_now(newest, media.now() or {}, now))
    out = reconnects.told(
        _fold_dropouts(out, restarts, live or {}, seen["returned"]),
        reads, called, source_of, DROPOUT_JOIN_S)
    _tell_restarts(restarts, seen)
    for ep in out:
        for key in ("_last", "_changed", "_back"):
            ep.pop(key, None)
    # Locks, doors and faults: which rows are a problem, and the routine ones
    # that fold (#1566). Read off fields every row already has; a row this
    # cannot read keeps the shape it had before.
    try:
        _mark_safety(out, classes)
    except Exception:  # noqa: BLE001 — the Timeline never fails on this
        for ep in out:
            ep.pop("problem", None)
            ep.pop("_routine", None)
    out = _fold_repeats(out, now, unseen)
    out = _fold_live(out, now)
    out = _mark_restarts(out, restarts, now)
    _mark_unseen(out, classes, unseen, now)
    out.extend(restarts)
    for ep in out:
        ep.pop("_routine", None)
        ep.pop("_all", None)
        eid = ep.get("entity_id") or ""
        _say(ep, classes.get(eid, ""), (own_names or {}).get(eid, ""))
    out = media.finish(out, now, platforms or {}, integration_name)
    _name_rows(out, classes)
    out = _fold_together(out)
    # In each section a safety problem reads first, then every row by its
    # latest change, a fold's included: placed after the others, the newest
    # thing a lock did was under what other devices did the day before.
    out.sort(key=lambda e: (_ORDER[e["subject"]], not e.get("problem"),
                            -e["ended"], -e["started"]))
    kinds: dict[str, int] = {}
    for ep in out:
        kinds[ep["subject"]] = kinds.get(ep["subject"], 0) + 1
    return {"episodes": out, "dropped": dropped, "kinds": kinds,
            "stayed": seen["stayed"]}


def _say(ep: dict, device_class: str, own: str) -> None:
    """A row in words: where it began and ended, the state the house gives
    where that differs, and the changes a folded row opens onto. ``flag`` is
    on a safety problem whose state does not say what is wrong (a lock
    "jammed", a siren "on")."""
    if ep.get("kind") == "restart":
        return
    eid, first, last = ep.get("entity_id") or "", ep.get("first"), ep.get("last")
    through = leads(eid or (ep.get("entities") or [""])[0])
    if _norm(first) in through and _norm(first) != _norm(last):
        kept = [st for st in reversed(ep.get("states") or [])
                if _norm(st.get("state")) not in through]
        first = through[_norm(first)] or (kept[0]["state"] if kept else first)
    worded = said_words(eid, device_class, ep.get("name", ""), first or "",
                        last or "", own)
    if ep.get("problem") and not worded:
        ep["flag"] = True
    ep.update(worded or {"said_first": _plain(first), "said_last": _plain(last)})
    if ep.get("live") is not None:
        ep["live"] = state_said(eid, device_class, ep["live"], ep.get("name", ""), own)
    if ep.get("kind") == "repeat":
        ep["lines"] = lines([{**st, "name": ep.get("name")} for st in ep["lines"]],
                            eid, device_class, own)


# Covers one cause moved at once (#2437): a scene or an automation that
# closes the shades closes each shade AND the group holding them, and the
# Timeline listed every one of them as a row of its own for the same move.
# Rows of covers in one section, moved by the same named cause to the same
# state, starting within this long of the first, are one row.
TOGETHER_S = 30.0
TOGETHER_DOMAINS = frozenset({"cover"})


def _fold_together(episodes: list[dict]) -> list[dict]:
    """One row (`kind` "together") for covers one cause moved at once,
    opening onto the ones it holds (`entities`, `names`). Only finished or
    open single-entity rows with a recorded cause fold: a row nothing
    claims is not known to be one move, and a burst, a restart or a folded
    repeat is already a row about many changes."""
    groups: dict[tuple, list[list[dict]]] = {}
    for ep in sorted(episodes, key=lambda e: e.get("started") or 0):
        eid = str(ep.get("entity_id") or "")
        cause = str(ep.get("cause") or "unattributed")
        if (ep.get("kind") or not eid or cause == "unattributed"
                or domain_of(eid) not in TOGETHER_DOMAINS):
            continue
        key = (ep.get("subject"), domain_of(eid), cause,
               str(ep.get("by_name") or ""), ep.get("said_first"),
               ep.get("said_last"))
        runs = groups.setdefault(key, [])
        if runs and float(ep["started"]) - float(runs[-1][0]["started"]) <= TOGETHER_S:
            runs[-1].append(ep)
        else:
            runs.append([ep])
    folded: dict[int, dict] = {}
    gone: set[int] = set()
    for runs in groups.values():
        for rows in runs:
            if len({r["entity_id"] for r in rows}) < 2:
                continue
            # Led by the shortest name — a group is usually the plain
            # plural ("Lounge shades") and each member its longer name.
            rows.sort(key=lambda r: (len(r.get("called") or r.get("name") or ""),
                                     r.get("called") or r.get("name") or ""))
            head = dict(rows[0])
            lead = head.get("called") or head.get("name") or head["entity_id"]
            more = len(rows) - 1
            head.update(
                kind="together", entity_id="",
                entities=[r["entity_id"] for r in rows][:MASS_KEEP],
                names=[r.get("called") or r.get("name") or r["entity_id"]
                       for r in rows][:MASS_KEEP],
                devices=len(rows),
                called=f"{lead} and {more} other{'s' if more > 1 else ''}",
                started=min(float(r["started"]) for r in rows),
                ended=max(float(r["ended"]) for r in rows),
                open=any(r.get("open") for r in rows),
                count=sum(int(r.get("count") or 0) for r in rows))
            head["duration_s"] = max(float(r.get("duration_s") or 0) for r in rows)
            folded[id(rows[0])] = head
            gone.update(id(r) for r in rows[1:])
    return [folded.get(id(ep), ep) for ep in episodes if id(ep) not in gone]


def _mass_changes(rows: list[dict], platforms: dict[str, str],
                  came_back_moved: set[int], guarded
                  ) -> tuple[list[dict], set[int]]:
    """The same-second bursts nothing caused, as one row each, and the `id`
    of every change they took.

    Keyed on the SECOND and the state the entities moved TO, never on a
    window: two lights switched off a few seconds apart are two things
    somebody did, where forty trackers switching to `home` in one second
    is a reload. A burst over mostly the same entities within
    ``MASS_JOIN_S`` joins the row before it, which is what makes
    "unavailable" and "home" twelve seconds later one row — unless they
    came back in another state (`_read_restarts`' ``moved``): that is
    something that happened, and stays a row of its own.

    A door, a lock or a safety sensor (``guarded``) that changes in the
    second a room's lights do is not one of them: taken into their burst, its
    closing was gone from its own row, which then read open until the next
    one. Only going offline and coming back from it, or as many of its own
    kind at once, is a burst for those.
    """
    buckets: dict[tuple[int, str, bool, bool], dict[str, int]] = {}
    called: dict[str, str] = {}
    was: dict[str, str] = {}
    for i, a in enumerate(rows):
        eid, state = str(a["entity_id"]), _norm(a.get("state"))
        called.setdefault(eid, str(a.get("name") or ""))
        apart = guarded(eid) and not DROPOUT_STATES & {state, was.get(eid)}
        was[eid] = state
        if (a.get("cause") or "unattributed") != "unattributed":
            continue
        key = (int(float(a.get("ts") or 0)), state,
               id(a) in came_back_moved, apart)
        buckets.setdefault(key, {})[eid] = i
    mass = sorted(((k, v) for k, v in buckets.items() if len(v) >= MASS_MIN),
                  key=lambda kv: kv[0][0])
    if not mass:
        return [], set()
    taken: set[int] = set()
    made: list[dict] = []
    for (_second, _state, moved, _apart), members in mass:
        taken.update(members.values())
        ents = set(members)
        state = str(rows[next(iter(members.values()))].get("state") or "")
        ts = min(float(rows[i].get("ts") or 0) for i in members.values())
        joined = None
        for prev in reversed(made):
            if ts - prev["ended"] > MASS_JOIN_S:
                break
            if moved and _is_dropout(prev):
                continue
            overlap = len(ents & prev["_last"].keys())
            if overlap * 2 >= min(len(ents), len(prev["_last"])):
                joined = prev
                break
        if joined is not None:
            joined["_last"].update(dict.fromkeys(ents, state))
            joined["ended"] = max(joined["ended"], ts)
            joined["last"] = state
            joined["count"] += len(members)
            joined["states"].append({"ts": ts, "state": state,
                                     "cause": "unattributed", "by_name": "",
                                     "entities": len(members)})
            continue
        made.append({
            "subject": "system", "kind": "mass", "entity_id": "",
            "started": ts, "ended": ts, "count": len(members),
            "first": state, "last": state,
            "states": [{"ts": ts, "state": state, "cause": "unattributed",
                        "by_name": "", "entities": len(members)}],
            "causes": {"unattributed": len(members)},
            "cause": "unattributed", "by_name": "",
            # Each member's own last state in the burst, uncapped: a row
            # that joined a return burst over half the same devices is not
            # a row in which all of them returned (#1140). Read by
            # `_fold_dropouts`, and taken off before the payload leaves.
            "_last": dict.fromkeys(ents, state),
        })
    for ep in made:
        ents = sorted(ep["_last"])
        names = {integration_name(platforms.get(e, "")) for e in ents}
        source = names.pop() if len(names) == 1 else ""
        ep["entities"] = ents[:MASS_KEEP]
        ep["devices"] = len(ents)
        ep["integration"] = source
        # By what the first of them is called, then how many more: "6 devices"
        # said how many and never which.
        said = sorted(called.get(e) or e for e in ents)
        more = len(said) - 1
        lead = (said[0] if more == 0 else f"{said[0]} and {said[1]}" if more == 1
                else f"{said[0]} and {more} others")
        ep["name"] = lead + (f" from {source}" if source else "")
        ep["open"] = False
        ep["duration_s"] = max(0.0, ep["ended"] - ep["started"])
        ep["states"] = list(reversed(ep["states"]))[:MAX_STATES]
    return made, {id(rows[i]) for i in taken}


def _outside(rows: list[dict], burst: set[int]) -> list[dict]:
    """The changes, oldest first, that make each device's own rows: all but
    the ones a burst took, and of those the one that ends what its device was
    doing. A light switched off in a burst of lights is not on until the next
    time somebody switches it off."""
    out: list[dict] = []
    stood: dict[str, str] = {}
    for a in rows:
        eid, state = str(a["entity_id"]), _norm(a.get("state"))
        if id(a) in burst and (not _active(stood.get(eid, "")) or _active(state)
                               or state in DROPOUT_STATES):
            continue
        stood[eid] = state
        out.append(a)
    return out


def _agree_with_now(newest: list[dict], live: dict[str, dict],
                    now: float | None) -> list[dict]:
    """Make each entity's newest episode agree with the state it is in NOW.

    The logbook can miss a transition — a thermostat going unavailable
    across a restart is the one that was caught — so the newest episode
    can claim a state the entity left hours ago. When the live state
    differs, the episode ends at the live `last_changed` and the live
    state becomes an episode of its own, open, because it is what the
    entity is doing now. Returns the episodes it adds.

    A `last_changed` no later than the episode's own end is a disagreement
    this cannot resolve (the logbook holds a change the state does not),
    so the episode is only marked with what it says now and stops claiming
    to be still going — it is certainly not.
    """
    added: list[dict] = []
    for ep in newest:
        row = live.get(ep["entity_id"])
        if not isinstance(row, dict) or row.get("state") is None:
            continue
        state = str(row.get("state"))
        if _norm(state) == _norm(ep["last"]):
            continue
        ep["live"] = state
        try:
            changed = float(row.get("last_changed") or 0)
        except (TypeError, ValueError):
            changed = 0.0
        if now:
            changed = min(changed, float(now))
        if changed <= ep["ended"]:
            if ep["open"]:
                ep["open"] = False
                ep["duration_s"] = max(0.0, ep["ended"] - ep["started"])
            continue
        ep["open"] = False
        ep["ended"] = changed
        ep["duration_s"] = max(0.0, changed - ep["started"])
        upto = float(now) if now else changed
        added.append({
            "subject": ep["subject"], "entity_id": ep["entity_id"],
            "name": ep["name"], "started": changed, "ended": changed,
            "count": 0, "first": state, "last": state,
            "states": [{"ts": changed, "state": state,
                        "cause": "unattributed", "by_name": ""}],
            "causes": {}, "cause": "unattributed", "by_name": "",
            # Read off the house rather than the logbook: the dropout and
            # repeat folds leave it alone, and `_fold_live` then makes it
            # the end of the row before it.
            "from_live": True, "open": True,
            "duration_s": max(0.0, upto - changed),
        })
    return added


def _fold_live(episodes: list[dict], now: float | None) -> list[dict]:
    """The state the house is in now, as the end of the row it ends (#1991).

    `_agree_with_now` reads it as a row of its own (`from_live`) or a mark
    on the newest row (`live`), which is what the dropout and repeat folds
    above need to tell a device that came back from one that did not. Shown
    that way, each blind the logbook missed closing was an "open" row and a
    second "closed" row noting that the logbook had none, unlike every other
    blind's one "open → closed". So once those folds are done, the live
    state ends the entity's newest row: its last state, and its end when
    the house says when it changed. A row a fold took away (a restart's, a
    repeat's) leaves the live row standing as an ordinary row."""
    newest: dict[str, dict] = {}
    for ep in episodes:
        if ep.get("kind") or ep.get("from_live") or not ep.get("entity_id"):
            continue
        was = newest.get(ep["entity_id"])
        if was is None or ep["ended"] > was["ended"]:
            newest[ep["entity_id"]] = ep
    out: list[dict] = []
    for ep in episodes:
        if ep.get("from_live"):
            into = newest.get(ep.get("entity_id"))
            if into is None or into["ended"] > ep["started"]:
                ep.pop("from_live", None)
                out.append(ep)
                continue
            into["last"] = ep["last"]
            into["ended"] = ep["started"]
            into["count"] = int(into.get("count") or 0) + 1
            into["states"] = ([{"ts": ep["started"], "state": ep["last"],
                                "cause": "unattributed", "by_name": ""}]
                              + list(into.get("states") or []))[:MAX_STATES]
            into["open"] = _active(ep["last"])
            upto = float(now) if (into["open"] and now) else into["ended"]
            into["duration_s"] = max(0.0, upto - into["started"])
            into.pop("live", None)
            continue
        if ep.get("live") is not None and newest.get(ep.get("entity_id")) is ep:
            # The logbook holds a change the state does not: the row ends
            # in what the house says now, at the time the logbook gives.
            ep["last"] = str(ep.pop("live"))
        out.append(ep)
    return out


def restart_episodes(lifecycle: list[dict]) -> list[dict]:
    """Home Assistant's own starts and stops, as rows.

    A stop and the start after it are ONE restart: the gap between them is
    how long the house had no Home Assistant, which is the number worth
    having. A start with no stop before it in the window is still a row —
    a power cut leaves no stop behind it, and that is when it matters most.
    """
    out: list[dict] = []
    pending: float | None = None

    def row(started: float, ended: float, first: str, last: str,
            name: str, count: int) -> dict:
        return {
            "subject": "system", "kind": "restart", "entity_id": "",
            "name": name, "started": started, "ended": ended,
            "count": count, "first": first, "last": last,
            "states": [], "causes": {}, "cause": "unattributed",
            "by_name": "", "open": False,
            "duration_s": max(0.0, ended - started),
        }

    for ev in sorted(lifecycle or [], key=lambda e: e.get("ts") or 0):
        ts = float(ev.get("ts") or 0)
        if ev.get("event") == "stopped":
            if pending is not None:
                out.append(row(pending, pending, "stopped", "stopped",
                               "Home Assistant stopped", 1))
            pending = ts
        elif ev.get("event") == "started":
            if pending is not None and ts - pending <= RESTART_PAIR_S:
                out.append(row(pending, ts, "stopped", "started",
                               "Home Assistant restarted", 2))
            else:
                if pending is not None:
                    out.append(row(pending, pending, "stopped", "stopped",
                                   "Home Assistant stopped", 1))
                out.append(row(ts, ts, "started", "started",
                               "Home Assistant started", 1))
            pending = None
    if pending is not None:
        out.append(row(pending, pending, "stopped", "stopped",
                       "Home Assistant stopped", 1))
    return out


# The states a device is in while Home Assistant (or its integration)
# cannot reach it. A burst into one of them and back is plumbing, not
# something that happened in the house.
DROPOUT_STATES = frozenset({"unavailable", "unknown"})
# How close two dropout bursts are to be one event: a restart takes things
# away over a few seconds and brings them back over a couple of minutes,
# integration by integration.
DROPOUT_JOIN_S = 300.0
# A single entity's dropout is part of a burst only while it is this short:
# one that stayed unavailable for an hour is a device that did not come
# back, which is worth its own row.
DROPOUT_MAX_CHANGES = 3


def _set_up_from(restart: dict) -> float:
    """The earliest a device can be back from this restart."""
    return restart["started"] - (RESTART_SETUP_S
                                 if restart["first"] == "started"
                                 else RESTART_BEFORE_S)


def _with_returns(rows: list[dict], live: dict[str, dict] | None) -> list[dict]:
    """The changes, oldest first, with the return of each device whose last
    one is going offline and that answers now (``live``). Core logs no first
    state after a start, so one that was back that early has no line of its
    own, and was read as a new thing: "unlocked since" the restart."""
    rows = sorted(rows, key=lambda a: a.get("ts") or 0)
    back = []
    for eid, a in {str(a["entity_id"]): a for a in rows}.items():
        now_ = (live or {}).get(eid) or {}
        state, ts = str(now_.get("state") or ""), now_.get("last_changed") or 0
        if (_norm(a.get("state")) in DROPOUT_STATES and state
                and _norm(state) not in DROPOUT_STATES
                and float(ts) >= float(a.get("ts") or 0)):
            back.append({"ts": float(ts), "entity_id": eid, "state": state,
                         "name": a.get("name")})
    return sorted(rows + back, key=lambda a: a.get("ts") or 0)


def _unseen(rows: list[dict], restarts: list[dict]
            ) -> dict[str, list[tuple[float, float]]]:
    """When nobody could say what each entity was doing, as ``(from, to)``:
    offline, until its next real state, and for all of them (under "") while
    Home Assistant was not running. Read off every change, before a burst or a
    restart takes any of them. A start with no stop on record is a power cut
    that began some time after the last change before it."""
    out: dict[str, list[tuple[float, float]]] = {"": []}
    gone: dict[str, float] = {}
    for a in rows:
        eid, ts = str(a["entity_id"]), float(a.get("ts") or 0)
        if _norm(a.get("state")) in DROPOUT_STATES:
            gone.setdefault(eid, ts)
        elif eid in gone:
            out.setdefault(eid, []).append((gone.pop(eid), ts))
    for eid, ts in gone.items():
        out.setdefault(eid, []).append((ts, float("inf")))
    for r in restarts:
        began, back = r["started"], r["ended"]
        if r["first"] == "started":
            began = max((float(a.get("ts") or 0) for a in rows
                         if float(a.get("ts") or 0) < back), default=began)
        elif r["last"] == "stopped":
            back = min((float(a.get("ts") or 0) for a in rows
                        if float(a.get("ts") or 0) > began),
                       default=float("inf"))
        out[""].append((began, back))
    return out


def _known(turn: list, gaps: list[tuple[float, float]], upto: float
           ) -> tuple[float, bool]:
    """How long of one stretch is known (`_turns`; one still going runs to
    ``upto``): the longest part of it with no gap in it, and whether that is
    all of it. A door opened, then offline for ten hours and shut when it came
    back, was not open for ten hours as far as anybody knows."""
    begin, end = turn[0], upto if turn[1] is None else turn[1]
    best, whole = 0.0, True
    for off, back in sorted(gaps):
        if off >= end or back < begin or (back == begin and off == back):
            continue
        whole = False
        best = max(best, off - begin)
        begin = max(begin, min(back, end))
    return max(best, end - begin), whole


def _mark_unseen(episodes: list[dict], classes: dict,
                 unseen: dict[str, list[tuple[float, float]]],
                 now: float | None) -> None:
    """Stamp ``unseen`` on a row of its own in the `GUARDED` sections whose
    thing went offline while it was open, unlocked or reporting: how long that
    was is not known, and the row does not say."""
    for ep in episodes:
        eid = str(ep.get("entity_id") or "")
        if ep.get("kind") or not eid or ep.get("subject") not in GUARDED:
            continue
        into = _cycle(eid, classes)[0]
        gaps = unseen.get(eid, []) + unseen[""]
        upto = float(now) if ep.get("open") and now else ep["ended"]
        states = [st for st in _settled(ep.get("_all") or [], eid)
                  if _norm(st["state"]) not in DROPOUT_STATES
                  and ep["started"] <= float(st.get("ts") or 0) <= ep["ended"]]
        if any(not _known(t, gaps, upto)[1] for t in _turns(states, into)):
            ep["unseen"] = True


def _read_restarts(rows: list[dict], restarts: list[dict],
                   before: dict[str, str] | None,
                   classes: dict[str, str]) -> dict:
    """Each change read against the state its entity stood in before it.

    Home Assistant logs every device again as it comes back from a restart,
    in the state it already had, and each was a row, one per door, lock,
    blind and light in the house. A device that came back as it was did
    nothing, so its line is taken out here and counted on the restart
    (`_tell_restarts`), and the row it had before runs on with the time it
    really began. One that came back in another state did something, whatever
    hid it, and keeps its row: that is a door somebody opened while nothing
    was watching.

    What it stood in is its last state in the window, or the one ``before``
    gives for the moment the window opened. Where neither knows, a door, a
    lock or an alarm is taken to be as it was only when it reads shut
    (`GUARDED`, `SHUT_STATES`). Nothing is taken out where no restart is on
    record.

    ``rows`` is what is left; ``back`` the entities each restart brought
    back and ``out`` how many lines that took out, by the restart's `id`;
    ``over`` that restart for the `id` of each "unavailable" line its device
    came back from; ``changed`` the `id` of each line that is a real change,
    and ``moved`` of those that were also a return; ``returned`` when each
    entity came back; ``stayed`` the people a restart logged again, for
    `away_spans`; ``asked`` whoever `before` is needed for."""
    stood: dict[str, str] = {}
    gone: dict[str, list[dict]] = {}
    for eid, state in (before or {}).items():
        if _norm(state) in DROPOUT_STATES:
            gone[eid] = []
        else:
            stood[eid] = _norm(state)
    seen: dict = {"rows": [], "back": {}, "out": {}, "over": {},
                  "changed": set(), "moved": set(), "returned": {},
                  "stayed": [], "asked": set()}
    for a in rows:
        eid, state = str(a["entity_id"]), _norm(a.get("state"))
        ts = float(a.get("ts") or 0)
        if state in DROPOUT_STATES:
            gone.setdefault(eid, []).append(a)
            seen["rows"].append(a)
            continue
        was_out, known = gone.pop(eid, None), stood.get(eid)
        stood[eid] = state
        if was_out:
            seen["returned"].setdefault(eid, []).append(ts)
        restart = next((r for r in reversed(restarts)
                        if _set_up_from(r) <= ts
                        <= r["ended"] + RESTART_AFTER_S), None)
        if (a.get("cause") or "unattributed") != "unattributed" or (
                # Offline since before the restart: coming back is its news.
                was_out is not None and restart is not None and not (
                    was_out and float(was_out[0].get("ts") or 0)
                    >= _set_up_from(restart))):
            restart = None
        guarded = subject_for(eid, classes.get(eid, "")) in GUARDED
        if known is not None:
            same = known == state
        elif restart is not None and not was_out and ts < restart["started"] - (
                RESTART_BEFORE_S if restart["first"] == "started" else 0):
            same = False        # nothing says the restart had begun
        else:
            same = (was_out is not None or restart is not None) and (
                not guarded or state in SHUT_STATES)
        if known is None and (restart is not None or (was_out and guarded)):
            seen["asked"].add(eid)
        if not same:
            seen["changed"].add(id(a))
            if was_out:
                seen["moved"].add(id(a))
        if restart is not None and (same or was_out):
            key = id(restart)
            seen["back"].setdefault(key, set()).add(eid)
            seen["over"].update((id(x), key) for x in was_out or ())
            seen["out"].setdefault(key, 0)
            if same:
                seen["out"][key] += 1
                if domain_of(eid) == "person":
                    seen["stayed"].append((ts, eid, state == "home"))
                continue
        seen["rows"].append(a)
    return seen


def unknown_before(actions: list[dict], classes: dict[str, str] | None = None,
                   lifecycle: list[dict] | None = None,
                   live: dict[str, dict] | None = None) -> list[str]:
    """The entities whose state as the window opened decides whether coming
    back changed anything (`_read_restarts`): what to fetch for `group`'s
    ``before``. Usually none, since most windows hold no restart."""
    rows = _with_returns([a for a in actions or [] if a.get("entity_id")
                          and not is_reading(str(a["entity_id"]))], live)
    return sorted(_read_restarts(rows, restart_episodes(lifecycle or []),
                                 None, classes or {})["asked"])


def _tell_restarts(restarts: list[dict], seen: dict) -> None:
    """How many devices each restart took down, how many of them are still
    offline (listed first), and the lines that were about nothing else, on
    its one row."""
    for r in restarts:
        off = r.pop("_off", set())
        ents = r.pop("_ents", set()) | seen["back"].get(id(r), set())
        r["count"] += seen["out"].get(id(r), 0)
        if ents:
            # "and came back" is said only when every one of them did.
            r.update(devices=len(ents), offline=len(off),
                     entities=_offline_first(ents, off))


def _is_dropout(ep: dict) -> bool:
    """An episode nothing caused that went unavailable (or unknown) and, at
    most, came back as it was: a collapsed burst whose states include a
    dropout, or one entity's short unavailable → back."""
    if (ep.get("kind") == "restart" or ep.get("_changed")
            or ep.get("cause") not in ("", "unattributed")):
        return False
    if ep.get("kind") == "mass":
        return any(_norm(r.get("state")) in DROPOUT_STATES
                   for r in ep.get("states") or [])
    # One device's blip only when it came back: one still unavailable is a
    # device that did not, and that is its own row however short the run.
    return (_norm(ep.get("first")) in DROPOUT_STATES
            and _came_back(ep)
            and not ep.get("from_live")
            and int(ep.get("count") or 0) <= DROPOUT_MAX_CHANGES)


def _came_back(ep: dict) -> bool:
    """Whether a dropout episode ended reachable. Only `unavailable` is
    "not back": a scene or a button rests in `unknown` after every restart
    until it is next used, which is not a device that failed to return. A
    live state the logbook missed (`live`) is what it says now."""
    last = ep.get("live") if ep.get("live") is not None else ep.get("last")
    return _norm(last) != "unavailable"


def _is_return(ep: dict) -> bool:
    """One entity's short run, nothing caused, out of the dropout states and
    into the state it had: the shape of a device coming back on its own
    second after a burst took it away (a light's `off`, a tracker's
    `home`)."""
    return (not ep.get("kind") and bool(ep.get("entity_id"))
            and not ep.get("_changed")
            and ep.get("cause") in ("", "unattributed")
            and not ep.get("from_live")
            and _norm(ep.get("first")) not in DROPOUT_STATES
            and int(ep.get("count") or 0) <= DROPOUT_MAX_CHANGES)


def _fold_dropouts(episodes: list[dict], restarts: list[dict],
                   live: dict[str, dict], returned: dict[str, list[float]]
                   ) -> list[dict]:
    """A restart is ONE line, whatever it took down with it (#1121).

    A restart's two minutes read as "Light 1 and 32 others unavailable →
    off" and "Scene 1 and 79 others unavailable" above everything anybody
    did, beside a "Home Assistant restarted" row that already said why.
    So the dropout bursts (`_is_dropout`) that fall within
    ``DROPOUT_JOIN_S`` of each other are one event, and so is each of
    their devices coming back on its own second afterwards (`_is_return`:
    the returns are rarely in one second, so `_mass_changes` leaves them
    as a row per device). The event is folded:

    * into the restart row when the logbook holds one around it — it then
      carries the devices (`devices`, `entities`), how many of them are
      still offline (`offline`, those listed first), and opens onto them;
    * otherwise into one collapsed row of its own, which says how many
      devices dropped out and does NOT claim a restart nobody recorded.

    A device is still offline when its live state is `unavailable`, or,
    with no live state (a window paged back to), when the logbook last saw
    it `unavailable` and nothing of its own followed (``returned``, a return
    that carried an earlier row on included). Each device is read
    on its own: a burst's last state speaks for the burst, and a burst
    joined to a return burst over half the same devices said "came back"
    about the few that never did (#1140).

    A lone entity's blip is folded only into a burst or a restart: one
    device going unavailable on its own is that device's news, and so is
    one that has not come back; and one that came back in another state did
    something (`_changed`). Returns the episodes with the folded ones taken
    out (and the merged rows in)."""
    blips = sorted((e for e in episodes if _is_dropout(e)),
                   key=lambda e: e["started"])
    if not blips:
        return episodes
    clusters: list[list[dict]] = []
    for ep in blips:
        last = clusters[-1] if clusters else None
        if last is not None and ep["started"] - max(
                e["ended"] if e.get("kind") == "mass" else e["started"]
                for e in last) <= DROPOUT_JOIN_S:
            last.append(ep)
        else:
            clusters.append([ep])
    returns = [e for e in episodes if _is_return(e)]
    folded: set[int] = set()
    merged: list[dict] = []
    for cluster in clusters:
        start = cluster[0]["started"]
        restart = next((r for r in restarts
                        if r["started"] - RESTART_BEFORE_S <= start
                        <= r["ended"] + RESTART_AFTER_S), None)
        if restart is None and not any(
                e.get("kind") == "mass" and not e.get("reconnect")
                for e in cluster):
            continue                 # lone devices with nothing to join
        ents: set[str] = set()
        out: set[str] = set()        # the ones last seen unavailable
        for e in cluster:
            if e.get("kind") == "mass":
                last = e.get("_last") or dict.fromkeys(e.get("entities") or [],
                                                      e.get("last"))
                ents |= set(last)
                out |= {x for x, st in last.items()
                        if _norm(st) == "unavailable"}
            else:
                ents.add(e["entity_id"])
                if not _came_back(e):
                    out.add(e["entity_id"])
        upto = max(e["ended"] for e in cluster) + DROPOUT_JOIN_S
        came = [r for r in returns if id(r) not in folded
                and r["entity_id"] in ents and start <= r["started"] <= upto]
        out -= {x for x in ents if any(t >= start for t in returned.get(x, ()))}
        # What the house says now outranks the logbook, both ways.
        for x in ents:
            row = live.get(x)
            if isinstance(row, dict) and row.get("state") is not None:
                if _norm(row.get("state")) == "unavailable":
                    out.add(x)
                else:
                    out.discard(x)
        if restart is None and len(cluster) == 1 and not came:
            # One burst is already one row; it still says which of its
            # devices have not come back, and lists them first.
            cluster[0]["offline"] = len(out)
            cluster[0]["entities"] = _offline_first(ents, out)
            continue
        group_ = cluster + came
        folded.update(id(e) for e in group_)
        if restart is not None:
            # Said once for the whole restart (`_tell_restarts`).
            restart["count"] += sum(int(e.get("count") or 0) for e in group_)
            restart["_ents"] = restart.get("_ents", set()) | ents
            restart["_off"] = restart.get("_off", set()) | out
            continue
        ended = max(e.get("_back", e["ended"]) for e in group_)
        masses = sorted((e for e in cluster if e.get("kind") == "mass"),
                        key=lambda e: bool(e.get("reconnect")))
        # A door that came back on its own second is in the burst already.
        devices = max(len(ents), sum(
            int(e.get("devices") or 0) if e.get("kind") == "mass" else 1
            for e in cluster if not e.get("reconnect")))
        sources = {e.get("integration") or "" for e in masses}
        source = sources.pop() if len(sources) == 1 else ""
        states = sorted((r for e in masses for r in e.get("states") or []),
                        key=lambda r: r.get("ts") or 0)
        row = dict(masses[0])
        row.update({
            "started": start, "ended": ended,
            "count": sum(int(e.get("count") or 0) for e in group_),
            "first": "", "last": "",
            "states": list(reversed(states))[:MAX_STATES],
            "entities": _offline_first(ents, out), "devices": devices,
            "integration": source, "offline": len(out),
        })
        tail = f" · {len(out)} still offline" if out else " and came back"
        row["name"] = (f"{devices} devices from {source} went unavailable{tail}"
                       if source else
                       f"{devices} devices went unavailable together{tail}")
        row["duration_s"] = max(0.0, row["ended"] - row["started"])
        merged.append(row)
    return [e for e in episodes if id(e) not in folded] + merged


def _offline_first(ents: set[str], out: set[str]) -> list[str]:
    """The devices a folded row opens onto: the ones still offline first,
    since they are the news, then the ones that came back; capped."""
    return (sorted(out) + sorted(ents - out))[:MASS_KEEP]


def _mark_restarts(episodes: list[dict], restarts: list[dict],
                   now: float | None = None) -> list[dict]:
    """Mark the rows nothing caused that began around a restart.

    Only `unattributed` rows: an automation that ran at startup has its own
    cause and the restart is not it. The mark is the restart's own time,
    so the panel can say which one when a window holds two.

    The mark is about what happened around the restart and nothing later
    (#2081): a blind whose state was restored at midday and that closed at
    eight in the evening was one "open → closed" row from noon to eight,
    "Around the Home Assistant restart" — the evening's closing blamed on a
    restart hours before it. Such a row is split where its first change
    after the restart's window is (`_split_after`): the restored state keeps
    the mark, and what came later is a row of its own with its own cause.
    Returns the rows, split ones in place of the row they came from.
    """
    out: list[dict] = []
    for ep in episodes:
        if ep.get("kind") == "restart" or ep.get("cause") not in (
                "", "unattributed"):
            out.append(ep)
            continue
        for r in restarts:
            lo = r["started"] - RESTART_BEFORE_S
            hi = r["ended"] + RESTART_AFTER_S
            # A repeat that went on after it was not the restart's doing.
            if lo <= ep["started"] <= hi and not (
                    ep.get("kind") == "repeat" and ep["ended"] > hi):
                # A fold (a repeat, a burst) is already one thing; only an
                # entity's own run is split.
                head, tail = ((ep, None) if ep.get("kind")
                              else _split_after(ep, hi, now))
                head["near_restart"] = r["ended"]
                out.append(head)
                if tail is not None:
                    out.append(tail)
                break
        else:
            out.append(ep)
    return out


def _split_after(ep: dict, cut: float, now: float | None
                 ) -> tuple[dict, dict | None]:
    """The row up to `cut`, and the row of its changes after it (or None
    when it has none). Both read off the row's own states, which are newest
    first and capped: a row whose oldest kept state is already past the cut
    lost its head to the cap and is left whole."""
    states = list(reversed(ep.get("states") or []))
    before = [x for x in states if float(x.get("ts") or 0) <= cut]
    after = [x for x in states if float(x.get("ts") or 0) > cut]
    if not before or not after:
        return ep, None
    split_at = float(after[0]["ts"])
    head = {**ep, "last": str(before[-1]["state"]), "ended": split_at,
            "count": len(before), "states": list(reversed(before)),
            "open": False, "duration_s": max(0.0, split_at - ep["started"]),
            "causes": {}, "cause": "unattributed", "by_name": ""}
    for x in before:
        head["causes"][x["cause"]] = head["causes"].get(x["cause"], 0) + 1
    tail = {**ep, "first": str(after[0]["state"]), "started": split_at,
            "count": len(after), "states": list(reversed(after)),
            "causes": {}, "cause": "unattributed", "by_name": ""}
    for x in after:
        tail["causes"][x["cause"]] = tail["causes"].get(x["cause"], 0) + 1
    tail["open"] = _active(tail["last"])
    upto = float(now) if (tail["open"] and now) else tail["ended"]
    tail["duration_s"] = max(0.0, upto - split_at)
    named = {c: n for c, n in tail["causes"].items() if c != "unattributed"}
    if named:
        tail["cause"] = max(named.items(), key=lambda kv: kv[1])[0]
        tail["by_name"] = next((x["by_name"] for x in after
                                if x["cause"] == tail["cause"] and x["by_name"]), "")
    return head, tail


# What makes a device's rows one: this many alike, each starting within
# REPEAT_JOIN_S of the one before ended (`_bursts`). Something that happened
# at 3 am and again at 3 pm is two rows.
REPEAT_MIN = 2
REPEAT_JOIN_S = 1800.0
# Never folded for that: what the house's safety is read from (locks, alarms,
# the safety classes, doors and windows, a device's faults), people (each
# arrival is its own moment) and Home Assistant's own rows.
REPEAT_NEVER = GUARDED | {"people", "system"}

# ... except the routine ones (#1566): a lock unlocked and locked, a door
# opened and shut, a safety sensor or a fault reported and over, again and
# again, was a row each time. Such a row is `_routine` (`_mark_safety`): it
# holds nothing but its two plain states. Its repeats fold over the whole
# window, not only a burst, because "the side door was opened several times
# today" is the sentence a person would say. A jam, an alarm that went off or
# any other state never folds. A blind is not here: `_fold_together` reads
# those.
CYCLES = {"lock": (frozenset({"unlocked", "open"}), frozenset({"locked"})),
          "cover": (frozenset({"open"}), frozenset({"closed"})),
          "binary_sensor": (frozenset({"on"}), frozenset({"off"}))}
CYCLE_CLASSES = {"cover": frozenset({"door", "garage", "gate", "window"}),
                 "binary_sensor": DOOR_CLASSES | SAFETY_CLASSES}
# Open or unlocked for longer than this in one of them is worth saying (the
# page has its own copy, `EP_LONG_S`).
LONG_S = 600.0
# The states that make a Locks & safety row a problem: a lock that jammed,
# an alarm that went off, a siren sounding, a safety sensor still reporting.
PROBLEM_ANY = {"lock": frozenset({"jammed"}),
               "alarm_control_panel": frozenset({"triggered"})}
PROBLEM_LAST = {"siren": frozenset({"on"}), "binary_sensor": frozenset({"on"})}


def _turns(states: list[dict], into) -> list[list]:
    """``[began, ended or None]`` for each time the changes, oldest first,
    went into one of the states ``into``."""
    out: list[list] = []
    inside = False
    for st in states:
        now_in = _norm(st.get("state")) in into
        if now_in and not inside:
            out.append([float(st.get("ts") or 0), None])
        elif inside and not now_in:
            out[-1][1] = float(st.get("ts") or 0)
        inside = now_in
    return out


def _cycle(entity_id: str, classes: dict) -> tuple:
    """The states this is used in and the ones it is normal in, or two empty
    sets for a thing whose repeats never fold."""
    domain = domain_of(entity_id)
    klass = str(classes.get(entity_id) or "").strip().lower()
    if domain not in CYCLES or klass not in CYCLE_CLASSES.get(domain, {klass}):
        return frozenset(), frozenset()
    return CYCLES[domain]


def _mark_safety(episodes: list[dict], classes: dict | None) -> None:
    """Stamp the rows of the `GUARDED` sections: ``problem`` on one that is a
    safety problem, ``_routine`` on one that may fold with its device's others:
    it holds nothing but the two plain states, going offline in between or
    not. Only rows with an entity, never a burst or a restart."""
    classes = classes if isinstance(classes, dict) else {}
    for ep in episodes:
        entity_id = str(ep.get("entity_id") or "")
        if ep.get("subject") not in GUARDED or ep.get("kind") or not entity_id:
            continue
        domain = domain_of(entity_id)
        states = _settled(ep.get("_all") or ep.get("states") or [], entity_id)
        seen = {_norm(st.get("state")) for st in states}
        last = _norm(ep.get("last"))
        if ep["subject"] != "openings":
            if seen & PROBLEM_ANY.get(domain, frozenset()):
                ep["problem"] = True
                continue
            if last in PROBLEM_LAST.get(domain, frozenset()):
                ep["problem"] = True
        used, normal = _cycle(entity_id, classes)
        plain = seen - DROPOUT_STATES
        # One the house reads otherwise now (`live`) is not known to be over,
        # and a row about nothing but going offline is that device's news.
        if (plain and plain <= used | normal and ep.get("live") is None
                and (plain & used or plain == seen)):
            ep["_routine"] = True


def _bursts(rows: list[dict], gap: float) -> list[dict]:
    """The rows of one device that are the same short thing again and again
    (#1303): the same first and last state, every one finished and shorter
    than its section's own gap (a pause that would have ended the episode
    anyway), each starting within `REPEAT_JOIN_S` of the one before."""
    runs: dict[tuple, list[list[dict]]] = {}
    for ep in rows:
        if ep.get("open") or float(ep.get("duration_s") or 0) >= gap:
            continue
        mine = runs.setdefault((ep.get("first"), ep.get("last")), [])
        if mine and ep["started"] - mine[-1][-1]["ended"] <= REPEAT_JOIN_S:
            mine[-1].append(ep)
        else:
            mine.append([ep])
    return [ep for mine in runs.values() for run in mine
            if len(run) >= REPEAT_MIN for ep in run]


def _alike(rows: list[dict], gap: float) -> tuple[list[dict], frozenset]:
    """Which rows of a device outside the `GUARDED` sections are one row, and
    the states it is counted going into. None without a burst (`_bursts`): a
    3 am and a 3 pm row stay two. With one, every row that did nothing the
    burst did not is in it, or the count left out the rows beside it."""
    burst = _bursts(rows, gap)
    if not burst:
        return [], frozenset()
    burst.sort(key=lambda e: e["started"])
    inside = {id(e) for e in burst}
    did = {_norm(st["state"]) for e in burst for st in e["_all"]}
    kept = [e for e in rows if id(e) in inside or (
        _norm(e.get("last")) not in DROPOUT_STATES
        and {_norm(st["state"]) for st in e["_all"]} <= did | DROPOUT_STATES)]
    first = _norm(_settled(burst[-1]["_all"], burst[-1]["entity_id"])[0]["state"])
    return kept, frozenset({first})


def _fold_repeats(episodes: list[dict], now: float | None = None,
                  unseen: dict | None = None) -> list[dict]:
    """One row in a section for a device that did the same thing again and
    again: a sensor going on and back off every few minutes was a row a
    flip, by the minute, and the first group read like a log.

    A lock, a door, a safety sensor or a fault (`_mark_safety`) folds over
    the whole window as soon as it was used twice; anything else needs a
    burst (`_alike`). Either way **the row is all of that device's rows**:
    with some of them left beside it, its count was short and nothing said
    so. Left apart are a jam or an alarm that went off, one in another state
    and one the house reads otherwise now (`live`). People and Home Assistant never fold, nor
    does a count section, whose rows already say how many.

    The folded row is `kind` "repeat", spanning the first to the last, its
    changes and causes summed, so the cause and an undo still land on it.
    ``times`` counts how often it went into its first state, never the rows,
    and ``lines`` holds every change behind it, so what a press lists is what
    was counted. ``open`` with ``since`` says it is in that state now. One in
    a `GUARDED` section says when it was ``last_at``, and a door's or a lock's
    the ``longest_s`` it stood open: one stretch, from going into that state
    to leaving it. A stretch it was offline in (`_unseen`) counts only for as
    long as it was seen (`_known`), and then ``longest_s`` is ``at_least``
    that. ``offline_since`` is on one that went offline and has not come back,
    with ``offline_in`` when it was open, unlocked or reporting then."""
    devices: dict[tuple, list[dict]] = {}
    for ep in episodes:
        spec = _BY_ID.get(ep.get("subject"), {})
        routine = ep.get("_routine") is True
        if (ep.get("kind") or ep.get("from_live") or ep.get("live") is not None
                or not ep.get("entity_id") or spec.get("reads") == "count"
                or (ep.get("problem") or ep.get("subject") in REPEAT_NEVER)
                and not routine):
            continue
        devices.setdefault((ep["subject"], ep["entity_id"]), []).append(ep)
    folded: dict[int, dict] = {}
    gone: set[int] = set()
    for (subject, entity_id), rows in devices.items():
        rows.sort(key=lambda e: e["started"])
        guarded = subject in GUARDED
        if guarded:
            into = CYCLES[domain_of(entity_id)][0]
        else:
            rows, into = _alike(rows, _BY_ID[subject]["gap_s"])
        told = {id(r): [st for st in _settled(r["_all"], entity_id)
                        if _norm(st["state"]) not in DROPOUT_STATES]
                or r["_all"] for r in rows}
        # A door's or a lock's changes are read as one run, so an opening in
        # one row and its closing in the next are one.
        turns = [t for states in (
                     [[st for r in rows for st in told[id(r)]]] if guarded
                     else [told[id(r)] for r in rows])
                 for t in _turns(states, into)]
        if guarded and len(turns) < 2:
            # Once is no fold, but a shut door that was opened and shut again
            # is no row reading "closed".
            # One that has not come back from offline stays its own.
            rows = [r for r in rows if not r.get("open")
                    and _norm(r.get("last")) not in DROPOUT_STATES
                    and _norm(told[id(r)][0]["state"]) not in into
                    and any(_norm(st["state"]) in into for st in told[id(r)])]
        if not rows or not turns:
            continue
        head = dict(rows[-1])
        causes: dict[str, int] = {}
        for r in rows:
            for c, n in (r.get("causes") or {}).items():
                causes[c] = causes.get(c, 0) + n
        named = {c: n for c, n in causes.items() if c != "unattributed"}
        cause = (max(named.items(), key=lambda kv: kv[1])[0]
                 if named else "unattributed")
        by_name = next((r.get("by_name") for r in reversed(rows)
                        if r.get("cause") == cause and r.get("by_name")), "")
        states = sorted((st for r in rows for st in r.get("states") or []),
                        key=lambda st: -float(st.get("ts") or 0))
        head["first"] = next(st["state"] for r in reversed(rows)
                             for st in reversed(told[id(r)])
                             if _norm(st["state"]) in into)
        gaps = (unseen or {}).get(entity_id, []) + (unseen or {}).get("", [])
        off = _norm(head.get("last")) in DROPOUT_STATES
        upto = float(now) if now and not off else head["ended"]
        known = [_known(t, gaps, upto) for t in turns] if guarded \
            else [(0.0, True)] * len(turns)
        if head.get("open") and known[-1][1]:
            head["since"] = (turns[-1][0] if turns[-1][1] is None
                             else head["ended"])
        if guarded:
            head["last_at"] = turns[-1][0]
            # Offline before it was seen to end is a stretch without its end.
            whole = all(all_of_it for _s, all_of_it in known) \
                and not (off and turns[-1][1] is None)
            if off:
                head["offline_since"] = next(
                    (g[0] for g in gaps if g[1] == float("inf")), head["ended"])
                head["offline_in"] = turns[-1][1] is None
            if subject == "openings" or domain_of(entity_id) == "lock":
                head["longest_s"] = max(seen_s for seen_s, _w in known)
                head["at_least"] = not whole
            elif whole and not off and not head.get("open"):
                # Every one of them was seen to end on the normal state.
                head["cleared"] = True
            elif not whole and not off:
                head["unseen"] = True
        head.update(kind="repeat", times=len(turns),
                    lines=[st for r in rows
                           for st in _settled(r["_all"], entity_id)],
                    started=rows[0]["started"], ended=rows[-1]["ended"],
                    count=sum(int(r.get("count") or 0) for r in rows),
                    duration_s=sum(float(r.get("duration_s") or 0)
                                   for r in rows),
                    causes=causes, cause=cause, by_name=by_name or "",
                    states=states[:MAX_STATES])
        folded[id(rows[-1])] = head
        gone.update(id(r) for r in rows[:-1])
    return [folded.get(id(ep), ep) for ep in episodes if id(ep) not in gone]


def _extend(ep: dict, a: dict, ts: float, state: str) -> None:
    ep["ended"] = ts
    ep["last"] = state
    ep["count"] += 1
    ep["states"].append({"ts": ts, "state": state,
                         "cause": a.get("cause") or "unattributed",
                         "by_name": str(a.get("by_name") or "")})
    _credit(ep, a)


def _credit(ep: dict, a: dict) -> None:
    cause = str(a.get("cause") or "unattributed")
    ep["causes"][cause] = ep["causes"].get(cause, 0) + 1


def _settle(ep: dict, now: float | None) -> None:
    """The numbers that are read off an episode once it is closed.

    ``duration_s`` is **how long this episode has covered**, which is one
    number with one meaning in both states it can be in: a light switched
    on at 18:00 and off at 23:00 has covered five hours and is finished,
    and one switched on at 18:00 with nothing since has covered whatever
    it is now and is not. `open` is which — carried rather than inferred
    from the number, because "0 s" about a light that has been on all
    evening is the reading a first cut produced and it is worse than none.

    The cause is the commonest one that is not `unattributed`: a run that a
    person started and an automation continued is a person's, and reading
    the first would make every automation's tidy-up its author.
    """
    ep["open"] = _active(ep["last"])
    upto = float(now) if (ep["open"] and now) else ep["ended"]
    ep["duration_s"] = max(0.0, upto - ep["started"])
    named = {c: n for c, n in ep["causes"].items() if c != "unattributed"}
    if named:
        ep["cause"] = max(named.items(), key=lambda kv: kv[1])[0]
        for row in ep["states"]:
            if row["cause"] == ep["cause"] and row["by_name"]:
                ep["by_name"] = row["by_name"]
                break
    else:
        ep["cause"] = "unattributed"
    # Newest first inside the row, and capped: the head of a forty-change
    # episode is the part nobody scrolls to. A fold counts all of them.
    ep["_all"] = list(ep["states"])
    ep["states"] = list(reversed(ep["states"]))[:MAX_STATES]


def sections(grouped: dict) -> list[dict]:
    """The episodes as the tab renders them: one block per subject that has
    something in it, capped, with the count of everything so a capped block
    can say what it is not showing."""
    out = []
    for spec in SUBJECTS:
        rows = [e for e in grouped.get("episodes") or []
                if e["subject"] == spec["id"]]
        if not rows:
            continue
        out.append({
            "id": spec["id"], "label": spec["label"], "blurb": spec["blurb"],
            "reads": spec["reads"],
            "total": len(rows), "episodes": rows[:MAX_ROWS],
            "changes": sum(e["count"] for e in rows),
        })
    return out


# ---------------------------------------------------------------------------
# What brAIn knows that a logbook does not
# ---------------------------------------------------------------------------

def away_spans(grouped: dict, now: float | None = None) -> list[dict]:
    """When the house was empty, out of the same window.

    This is the one overlay worth having for free: "the heating ran for two
    hours and nobody was in" is a sentence Home Assistant holds every fact
    for and has never said. It is derived from `person.*` episodes only —
    a `device_tracker` is a phone, and a phone on a charger in the hall is
    not a person.

    **A person never seen is not a person who was out.** The logbook carries
    CHANGES, so the state before anybody's first one is genuinely unknown,
    and reading that silence as "away" would report an empty house on every
    window where nobody moved. So the roster is taken FIRST — every person
    who changed anywhere in the window — and a span cannot open until every
    one of them has been seen at least once: walking the changes and
    claiming an empty house off whoever has been met so far reports one the
    instant the first person leaves, and closes it when the second is met
    still sitting at home, which is a span that never happened. That is
    `clear_resolved`'s rule in the half that claims something about a house
    rather than about a row.

    A span still running ends at ``now`` when there is one, and at the last
    thing that happened otherwise — never at the last person's own move,
    which is where it started and would make it zero seconds long.

    Somebody a restart logged again where they already were has no row
    (``stayed``), and is still somebody seen: at home then, or out.
    """
    people = [e for e in grouped.get("episodes") or []
              if e["subject"] == "people"
              and domain_of(e["entity_id"]) == "person"]
    if not people:
        return []
    # Every change any person made, oldest first, as (ts, entity, home).
    moves: list[tuple[float, str, bool]] = list(grouped.get("stayed") or ())
    for ep in people:
        for row in ep["states"]:
            moves.append((float(row["ts"]), ep["entity_id"],
                          str(row["state"]).strip().lower() == "home"))
    moves.sort(key=lambda m: m[0])
    roster = {eid for _ts, eid, _home in moves}
    known: dict[str, bool] = {}
    spans: list[dict] = []
    opened: float | None = None
    for ts, entity_id, home in moves:
        known[entity_id] = home
        everyone_out = len(known) == len(roster) and not any(known.values())
        if everyone_out and opened is None:
            opened = ts
        elif not everyone_out and opened is not None:
            spans.append({"start": opened, "end": ts})
            opened = None
    if opened is not None:
        last = max([float(now)] if now else [],
                   default=max((e["ended"] for e in grouped.get("episodes") or []),
                               default=opened))
        spans.append({"start": opened, "end": max(last, opened),
                      "ongoing": True})
    return [s for s in spans if s["end"] > s["start"]]


def within(spans: list[dict], ts: float) -> bool:
    """Whether an instant falls inside one of the spans."""
    return any(s["start"] <= ts <= s["end"] for s in spans or [])


def mark_overrides(grouped: dict, overrides: list[dict]) -> int:
    """Put each override on the episode it happened in.

    1.28's tab listed them in a block above the list, which is where they
    went to be skimmed: a count of "somebody put things back 4×" is not
    something anybody can act on, while *this* row being the one a person
    undid is. The block is gone and the mark is on the row.

    Keyed on the entity and the instant rather than on a join the miner
    could hand over, because an override is recorded against the PERSON's
    move and the episode it belongs to is the one that contains it.
    """
    marked = 0
    for o in overrides or []:
        ts = float(o.get("ts") or 0)
        entity_id = str(o.get("entity_id") or "")
        for ep in grouped.get("episodes") or []:
            if ((ep["entity_id"] == entity_id
                 or ep["subject"] == "media" and entity_id in ep.get("entities", ()))
                    and ep["started"] <= ts <= ep["ended"]):
                ep["undid"] = str(o.get("by_name") or o.get("by") or "")
                marked += 1
                break
    return marked


# ---------------------------------------------------------------------------
# The paragraph — the one part of this that costs anything
# ---------------------------------------------------------------------------
#
# Everything above is arithmetic over one fetch, so the tab is free however
# often somebody opens it. This is the other half, and it is a PRESS: a
# Claude run behind a tab that refreshes on every visit is the "refresh
# everything" button with a timer on it, which is the control this panel
# deleted.
#
# What the model is for is the SENTENCE, `brief.py`'s split exactly: the
# gathering is deterministic and capped before anything is spawned, so what
# is asked is "say what this adds up to", never "go and find something".

SUMMARY_TIMEOUT_S = 240
SUMMARY_MAX_TURNS = 16
# Enough for a day of a busy house, and few enough that the reply is a
# paragraph rather than a list read back.
SUMMARY_MAX_ROWS = 60
SUMMARY_MAX_WORDS = 90
# A four-word summary is worse than the silence it replaced — `brief.py`'s
# floor, for its reason.
SUMMARY_MIN_CHARS = 60

# Person-facing free text, and tool-less: the episodes ARE the input, and
# a run handed reading tools it was never told about went looking for the
# rows the tab deliberately leaves out. Written with `.replace` rather than
# `%` because the shared blocks are prose and prose may hold a percent sign.
SUMMARY_SYSTEM = prompt_kit.assemble(
    "You say what a window of time in one home ADDS UP TO, in one "
    "paragraph somebody reads above the timeline they are looking at.",
    inputs=(
        "You are given episodes already grouped from the logbook — what "
        "each thing did, when, for how long and what caused it — and when "
        "nobody was home."),
    tools="none",
    good=(
        "Prefers what somebody could not have got by looking — a run longer "
        "than the rest, something that happened while the house was empty, "
        "an automation a person undid — over an inventory of what is on "
        "the screen already. A quiet day is \"a quiet day\", not a list of "
        "the lights that came on."),
    example=(
        "\"A quiet evening. The lounge TV ran from 19:10 to 22:30, and the "
        "back door was opened once while nobody was home, at 17:20. The "
        "hall light's automation turned it off at 21:00 and somebody "
        "turned it back on a minute later.\""),
    rules="""\
- At most {{WORDS}} words, one paragraph, no greeting, no markdown, no
  bullet list.
- Write about the house, never about the person: "the house was empty
  from 09:10" is about the house; "they were at work" is not.
- Say what happened in household words, the way the rows put it ("the
  dryer reported a problem", "the dryer is running"), never a sensor's
  name with a raw state ("Dryer Problem on").
- Do not invent a cause. If an episode says nothing moved it, it says
  nothing moved it.
- Say something is still going on only of a row marked "(still)"; every
  other row is over. A row the household set aside is not evidence.""",
    output="Answer with the paragraph and nothing else.",
).replace("{{WORDS}}", str(SUMMARY_MAX_WORDS))


def summary_prompt(payload: dict, tz_name: str = "", set_aside=()) -> str:
    """The window, capped, as the text one run is handed.

    Built from the SECTIONS rather than from the raw actions: what is being
    summarised is what the person is looking at, and a model handed the
    four hundred underlying rows would write about the ones the tab
    deliberately does not show.

    ``set_aside`` is the entities the household said are broken or not
    worth tracking (`stop_watching.set_aside`): their rows are said as
    such and never as still going on (#2440).
    """
    import datetime as _dt

    def clock(ts: float) -> str:
        try:
            d = _dt.datetime.fromtimestamp(float(ts))
            # In the house's clock: the paragraph says these back (#2282).
            return numfmt.house_clock(d.hour, d.minute)
        except (ValueError, OSError, OverflowError):
            return "??:??"

    parts = [f"WINDOW: {clock(payload.get('start') or 0)} to "
             f"{clock(payload.get('end') or 0)}"
             + (f" ({tz_name})" if tz_name else "")]
    away = payload.get("away") or []
    if away:
        parts.append("NOBODY HOME: " + ", ".join(
            f"{clock(s['start'])}–{clock(s['end'])}"
            + (" (still)" if s.get("ongoing") else "") for s in away[:6]))
    budget = SUMMARY_MAX_ROWS
    for section in payload.get("sections") or []:
        if budget <= 0:
            break
        rows = section.get("episodes") or []
        take = rows[:max(1, min(len(rows), budget))]
        budget -= len(take)
        parts.append(f"\n{section['label'].upper()} "
                     f"({section.get('total', len(rows))} in this window):")
        for ep in take:
            first = ep.get("said_first") or ep["first"]
            last = ep.get("said_last") or ep["last"]
            bits = [f"- {ep.get('called') or ep['name']}: {first}"]
            if ep.get("kind") == "repeat":
                # Its span and its length are of all of them together.
                bits.append(f" {numfmt.times(ep['times'])}, "
                            f"{clock(ep['started'])} to {clock(ep['ended'])}")
                if float(ep.get("longest_s") or 0) >= LONG_S:
                    bits.append(", one of them for at least "
                                if ep.get("at_least") else ", the longest for ")
                    bits.append(f"{round(ep['longest_s'] / 60)} min")
                if ep.get("offline_since"):
                    bits.append(", offline since "
                                f"{clock(ep['offline_since'])}")
                if ep.get("cleared"):
                    bits.append(", all over")
                elif ep.get("unseen"):
                    bits.append(", offline for part of it")
            else:
                if last != first:
                    bits.append(f" to {last}")
                bits.append(f", {clock(ep['started'])}")
                if ep.get("unseen"):
                    bits.append(", offline for part of it, so for how long is "
                                "not known")
                elif ep["duration_s"] >= 60:
                    bits.append(f" for {round(ep['duration_s'] / 60)} min")
            members = [ep.get("entity_id")] if ep.get("entity_id") \
                else list(ep.get("entities") or [])
            doubted = any(e in set_aside for e in members if e)
            if ep["open"] and not doubted:
                bits.append(" (still)")
            if doubted:
                bits.append(" [the household said this sensor is broken or "
                            "not worth tracking: not evidence of anything]")
            if ep["count"] > 1 and ep.get("kind") != "repeat":
                bits.append(f", {ep['count']} changes")
            if ep.get("cause") and ep["cause"] != "unattributed":
                bits.append(f", by {ep['cause'].replace('_', ' ')}")
                if ep.get("by_name"):
                    bits.append(f" {ep['by_name']}")
            if ep.get("undid"):
                bits.append(" — a person undid this")
            parts.append("".join(bits))
    dropped = int(payload.get("dropped") or 0)
    if dropped:
        parts.append(f"\n({dropped} sensor readings in this window are not "
                     "listed — they are readings, not events.)")
    parts.append("\nSay what this adds up to.")
    return "\n".join(parts)


__all__ = [
    "ACTIVE_STATES", "COVER_CLASSES", "DOOR_CLASSES", "EVENT_WORDS",
    "INTEGRATION_NAMES", "PASSING", "said_words", "state_said", "lines",
    "device_kind", "with_kind",
    "DROPOUT_JOIN_S", "DROPOUT_STATES", "MASS_JOIN_S", "MASS_MIN", "MAX_ROWS", "MAX_STATES", "MOTION_CLASSES",
    "READINGS", "RESTART_AFTER_S", "RESTART_BEFORE_S", "RESTART_PAIR_S",
    "SAFETY_CLASSES", "integration_name", "restart_episodes",
    "SUBJECTS", "SUBJECT_IDS", "SUMMARY_MAX_ROWS", "SUMMARY_MAX_TURNS",
    "SUMMARY_MAX_WORDS", "SUMMARY_MIN_CHARS", "SUMMARY_SYSTEM",
    "SUMMARY_TIMEOUT_S", "away_spans", "domain_of", "group",
    "is_reading", "mark_overrides", "sections", "subject_for",
    "summary_prompt", "unknown_before", "within",
]
