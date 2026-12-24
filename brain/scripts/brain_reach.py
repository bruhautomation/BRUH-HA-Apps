#!/usr/bin/env python3
"""What a script, a scene, an automation or a group acts on.

The protected list is a promise about what brAIn acts on, and Home Assistant
has several ways to act on a thing without naming it in the call: a script
that runs a script, a group, a scene written into a step, a target worked out
from a template. `search/related` answers only for the ids written in the
steps themselves, so this reads the steps as well and follows what they run.

One reader for the two places that ask (the MCP server before a call, the
panel before it writes an automation or carries out a fix), so they cannot
disagree. Pure: nothing here talks to Home Assistant. `closure` is a generator
that yields what it needs read and is sent the answers, because the MCP server
asks over a blocking socket and the panel over an async one.
"""
from __future__ import annotations

import json
import re

ID_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
NAME_RE = re.compile(r"^[a-z0-9_]+$")
SCOPE_KEYS = ("area_id", "device_id", "label_id", "floor_id")
ENTITY_KEYS = frozenset({"entity_id", "entity_ids", "entities",
                         "snapshot_entities", "group_members"})

# The calls that RUN a script, a scene or an automation.
RUNS = {
    "script": frozenset({("script", "turn_on"), ("script", "toggle"),
                         ("homeassistant", "turn_on"), ("homeassistant", "toggle")}),
    "scene": frozenset({("scene", "turn_on"), ("homeassistant", "turn_on"),
                        ("homeassistant", "toggle")}),
    "automation": frozenset({("automation", "trigger")}),
}
# The services of the script domain itself; any other `script.<name>` is
# the script of that object id, run directly.
SCRIPT_OWN_SERVICES = frozenset({"turn_on", "turn_off", "toggle", "reload"})
# Domains whose services act on other domains' entities, so a target that
# cannot be read may be anything at all.
ANY_DOMAIN = frozenset({"homeassistant", "group", "scene", "script",
                        "automation"})

# Domains whose services act only on their own entities, so one of these on a
# room is about that kind of thing in it and nothing else there.
OWN_KIND = frozenset({
    "alarm_control_panel", "button", "camera", "climate", "cover", "fan",
    "humidifier", "input_boolean", "input_button", "input_number",
    "input_select", "input_text", "lawn_mower", "light", "lock",
    "media_player", "number", "remote", "select", "siren", "switch", "text",
    "vacuum", "valve", "water_heater"})

# Services that hand words to an assistant, which then acts on whatever they
# name: no entity in the call says what that is.
SENTENCE_SERVICES = frozenset({
    ("conversation", "process"),
    ("google_assistant_sdk", "send_text_command"),
    ("alexa_devices", "send_text_command")})
# The two kinds of "media" the Alexa Media Player integration reads as a
# sentence to say to Alexa, and as the name of an Alexa routine to run.
SENTENCE_MEDIA = frozenset({"custom", "routine"})

# Services that write to a Zigbee or Z-Wave device itself, whichever of its
# entities is named: `zwave_js.set_value` on a lock's battery sensor turns
# the lock.
RADIO_DOMAINS = frozenset({"zwave_js", "zha", "deconz"})
# How these reach a device without saying which one it is.
RADIO_UNNAMED = ("group", "field", "broadcast")

# What a switch can be shown as.
SHOWN_AS = ("cover", "fan", "light", "lock", "siren", "valve")

MAX_STEP_DEPTH = 25     # steps inside steps, in one script
MAX_ROUNDS = 6          # a script that runs a script that runs a script
MAX_CONTAINERS = 60

_STEP_KEYS = ("sequence", "then", "else", "default", "actions", "parallel")
_BLUEPRINT = (None, "comes from a blueprint, so its steps are not written in it")
# A blueprint's input that can name nothing: a number, a time, a duration.
_PLAIN_RE = re.compile(r"^[\d:.,%+\-\s]*$")


def templated(value) -> bool:
    return isinstance(value, str) and ("{{" in value or "{%" in value)


def is_entity_key(key) -> bool:
    key = str(key).lower()
    return (key in ENTITY_KEYS or key.endswith("_entity_id")
            or key.endswith("_entity_ids"))


def values(raw) -> list[str]:
    """Each target in one `entity_id:`, a template kept in one piece."""
    if isinstance(raw, dict):
        raw = list(raw)
    out = []
    for item in raw if isinstance(raw, (list, tuple, set)) else [raw]:
        if not isinstance(item, (str, int)) or isinstance(item, bool):
            continue
        text = str(item)
        out += [text] if templated(text) else text.split(",")
    return [x.strip() for x in out if x.strip()]


def containers(domain: str, service: str, entity_ids) -> list[str]:
    """The scripts, scenes and automations this call would run."""
    pair = (str(domain).strip().lower(), str(service).strip().lower())
    out = []
    if pair[0] == "script" and pair[1] not in SCRIPT_OWN_SERVICES \
            and NAME_RE.match(pair[1]):
        out.append(f"script.{pair[1]}")
    for eid in entity_ids:
        eid = str(eid).strip().lower()
        if pair in RUNS.get(eid.split(".", 1)[0], ()):
            out.append(eid)
    return list(dict.fromkeys(out))


def covered(domain: str | None, patterns) -> bool:
    """Whether something in this domain could be on the protected list."""
    if domain is None or domain in ANY_DOMAIN or domain in RADIO_DOMAINS:
        return bool(patterns)
    return any(p == "*" or p.split(".", 1)[0] == domain for p in patterns)


def members_of(attributes) -> list[str]:
    """What an entity passes a call on to, by its own state: a group's
    `entity_id` list, and the speakers a player is playing together with."""
    attributes = attributes if isinstance(attributes, dict) else {}
    return [str(x) for key in ("entity_id", "group_members")
            for x in (attributes.get(key) or ()
                      if isinstance(attributes.get(key), (list, tuple)) else ())]


def members_answer(eid: str, row, said: bool, twins=()) -> list:
    """What `closure` is sent for one ``("members", entity)``: the members in
    its state ``row``, the other half of a switch shown as another device, and
    a None among them where nobody could say what is in it.

    ``said`` is whether Home Assistant answered at all. An entity it has not
    got passes a call on to nothing; one it did not answer about may be a
    group, and a light or a cover can be one. A `group.…` is unread either
    way."""
    if isinstance(row, dict):
        return [*members_of(row.get("attributes")), *twins]
    unread = not said or eid.startswith("group.")
    return [*([None] if unread else []), *twins]


def has_covered_half(eid: str, patterns) -> bool:
    """Whether this could be half of a switch shown as another kind of device
    (`switch_as_x`) whose other half is on the protected list. A relay shown
    as the garage door IS the garage door, and names it nowhere."""
    kind = eid.split(".", 1)[0]
    others = SHOWN_AS if kind == "switch" else \
        ("switch",) if kind in SHOWN_AS else ()
    return any(covered(k, patterns) for k in others)


def could_hold(eid: str, patterns) -> bool:
    """Whether a call to this entity could reach something on the list through
    it, so its members are worth a question. A group of lights holds lights
    and nothing else, so with only a lock protected nothing is asked about one
    and an ordinary light answers as fast as it did."""
    kind = eid.split(".", 1)[0]
    return (kind not in OWN_KIND or covered(kind, patterns)
            or has_covered_half(eid, patterns))


def untold(found: dict, container: str) -> bool:
    """Whether nobody could say what this container acts on. `search/related`
    fails outright on a script that says `entity_id: all`, as a goodnight
    script does, and its own steps still tell."""
    return (found["related"].get(container) is None
            and container not in found["steps"])


def is_a_sentence(domain, service, data) -> bool:
    """Whether this call gives an assistant words to act on."""
    pair = (str(domain).lower(), str(service).lower())
    if pair != ("media_player", "play_media"):
        return pair in SENTENCE_SERVICES
    data = data if isinstance(data, dict) else {}
    media = data.get("media") if isinstance(data.get("media"), dict) else {}
    return any(str(x.get("media_content_type") or "").strip().lower()
               in SENTENCE_MEDIA for x in (data, media))


def radio_unsaid(data: dict, named) -> str:
    """Why a `RADIO_DOMAINS` call does not say which device it writes to, or
    "". ``named`` is what it names; deCONZ's `field` is a path inside that."""
    for key in RADIO_UNNAMED:
        if data.get(key) and not (key == "field" and named):
            return (f"its `{key}` does not say which devices it writes to, so "
                    "it cannot be checked against the protected list")
    return ""


def acts_on(domain: str | None, eid: str) -> bool:
    """Whether a service of this domain, sent to a room or a device, would
    act on this entity in it."""
    return domain not in OWN_KIND or eid.split(".", 1)[0] == domain


def read(config, before=None) -> dict:
    """What one script's, automation's or list of steps' own words act on.
    With ``before``, the same automation as it was: only what the steps it did
    not already hold, word for word, act on. An entity it named already is no
    answer, because a step that locks a door and one that unlocks it name the
    same door.

    ``{"entities": [...], "runs": [...], "scopes": [(key, id, domain or None)],
    "unread": [(domain or None, why)], "radio": [(domain, data)]}``. `unread`
    is what only a run would tell: a target from a template, an event other
    automations hear. The domain says what such a step could reach; None is
    anything. `radio` is what each `RADIO_DOMAINS` step sends, for the caller
    to look up which device that is.
    """
    held: set = set()
    if before is not None:
        _read(before, None, set(), held)
    return _read(config, before, held, set())


def _read(config, before, held: set, said: set) -> dict:
    out: dict = {"entities": [], "runs": [], "scopes": [], "unread": [],
                 "radio": []}
    if isinstance(config, (list, tuple)):
        config = {"sequence": list(config)}
    if not isinstance(config, dict):
        return out
    tops = [config.get(k) for k in ("sequence", "actions", "action")
            if config.get(k)]
    if config.get("use_blueprint") and not tops:
        _blueprint(config["use_blueprint"], before.get("use_blueprint")
                   if isinstance(before, dict) else None, out)
    for top in tops:
        _walk(top, out, 0, held, said)
    for key in ("entities", "runs", "scopes", "unread"):
        out[key] = list(dict.fromkeys(out[key]))
    return out


def _blueprint(now, was, out: dict) -> None:
    """A blueprint's steps are in a file of its own, so all an edit of one
    can be asked is which inputs it changes: a number or a time names
    nothing, an entity is checked like any other, and the rest cannot be."""
    if not (isinstance(now, dict) and isinstance(was, dict)
            and now.get("path") == was.get("path")):
        out["unread"].append(_BLUEPRINT)
        return
    had = was.get("input") if isinstance(was.get("input"), dict) else {}
    has = now.get("input") if isinstance(now.get("input"), dict) else {}
    todo = [has.get(k) for k in dict.fromkeys([*has, *had])
            if has.get(k) != had.get(k)]
    while todo:
        value = todo.pop()
        if isinstance(value, (list, tuple)):
            todo += value
        elif isinstance(value, dict):
            if any(key in SCOPE_KEYS for key in value):
                out["unread"].append(_BLUEPRINT)
            todo += value.values()
        elif isinstance(value, str) and not _PLAIN_RE.match(value):
            for eid in (x.strip().lower() for x in value.split(",")):
                if ID_RE.match(eid):
                    out["entities"].append(eid)
                    if eid.split(".", 1)[0] in RUNS:
                        out["runs"].append(eid)
                else:
                    out["unread"].append(_BLUEPRINT)


def _words(step) -> str:
    """One step without the steps inside it, to tell whether it changed."""
    if isinstance(step, dict):
        step = {"action" if key == "service" else str(key): value
                for key, value in step.items()
                if key not in (*_STEP_KEYS, "choose", "repeat", "alias")}
    return json.dumps(step, sort_keys=True, default=str)


def _walk(raw, out: dict, depth: int, held: set, said: set) -> None:
    if raw is None:
        return
    if depth > MAX_STEP_DEPTH:
        said.add(_words(raw))
        if _words(raw) not in held:
            out["unread"].append((None, "has steps nested too deep to read"))
        return
    for step in raw if isinstance(raw, (list, tuple)) else [raw]:
        if isinstance(step, (list, tuple)):
            _walk(step, out, depth + 1, held, said)
        if not isinstance(step, dict):
            continue                # a template on its own is a condition
        said.add(_words(step))
        if _words(step) not in held:
            _step(step, out)
        for key in _STEP_KEYS:
            _walk(step.get(key), out, depth + 1, held, said)
        choices = step.get("choose")
        for choice in choices if isinstance(choices, (list, tuple)) \
                else [choices]:
            if isinstance(choice, dict):
                _walk(choice.get("sequence"), out, depth + 1, held, said)
        if isinstance(step.get("repeat"), dict):
            _walk(step["repeat"].get("sequence"), out, depth + 1, held, said)


def _step(step: dict, out: dict) -> None:
    for key in ("action", "service", "service_template"):
        if isinstance(step.get(key), str) and step[key].strip():
            _call(step, step[key], out)
    if step.get("scene"):
        _targets("scene", "turn_on", [step["scene"]], out)
    if step.get("event") and not (step.get("trigger")
                                  or step.get("condition")):
        out["unread"].append((None, "fires an event, and which "
                                    "automations hear it is not written "
                                    "in it"))
    if step.get("device_id") and step.get("type") \
            and not step.get("condition"):
        kind = str(step.get("domain") or "").strip().lower() or None
        out["scopes"] += [("device_id", d, kind)
                          for d in values(step["device_id"])]
        out["entities"] += [e.lower() for e in values(step.get("entity_id"))
                            if ID_RE.match(e.lower())]


def _call(step: dict, name: str, out: dict) -> None:
    domain: str | None
    domain, _, service = name.strip().lower().partition(".")
    if templated(name):
        # `light.turn_{{ … }}` is still a light's action; `script.{{ … }}` or
        # a whole name from a template could be anything.
        if templated(domain) or "{" in domain or domain == "script":
            domain = None
            out["unread"].append((None, "works out which action it runs from "
                                        "a template"))
        service = ""
    named = values(step.get("entity_id"))
    sends: dict = {}
    for block in (step.get("target"), step.get("data"),
                  step.get("data_template")):
        if templated(block):
            out["unread"].append((domain, "works out what it acts on from a "
                                          "template"))
        if not isinstance(block, dict):
            continue
        sends.update(block)
        for key, value in block.items():
            if is_entity_key(key):
                named += values(value)
            elif key in SCOPE_KEYS:
                for sid in values(value):
                    if templated(sid):
                        out["unread"].append((domain, "works out what it acts "
                                                      "on from a template"))
                    else:
                        out["scopes"].append((key, sid, domain))
    _targets(domain, service, named, out)
    if domain in RADIO_DOMAINS:
        out["radio"].append((domain, {**sends, "entity_id": named}))


def _targets(domain: str | None, service: str, named: list, out: dict) -> None:
    ids = []
    for raw in named:
        eid = str(raw).strip().lower()
        if templated(eid):
            if (domain, service) == ("automation", "turn_off") \
                    and "".join(eid.split()) == "{{this.entity_id}}":
                continue            # itself, and nothing wider
            out["unread"].append((domain, "works out what it acts on from a "
                                          "template"))
        elif eid == "all":
            out["unread"].append((domain, "acts on everything of its kind at "
                                          "once"))
        elif ID_RE.match(eid):
            ids.append(eid)
        elif eid != "none":
            out["unread"].append((domain, f"acts on `{eid[:60]}`, which is "
                                          "not an entity id"))
    runs = containers(domain or "", service, ids) if service else \
        [i for i in ids if i.split(".", 1)[0] in RUNS]
    out["entities"] += [*ids, *runs]
    out["runs"] += runs


def closure(start, entities=()):
    """Everything the containers in ``start`` act on, followed to the end, and
    the members of every group among them and ``entities``.

    A generator. It yields lists of requests, each ``("related", container)``,
    ``("config", container)`` or ``("members", entity)``, and is sent a list
    of answers in the same order: `search/related`'s dict or None, the
    `script/config` or `automation/config` answer's config or None, and
    `members_answer`, or None when nothing could be asked. It returns::

        {"related": {container: answer}, "entities": {entity: via},
         "scopes": [(key, id, domain, container)],
         "unread": [(what, domain, why)], "radio": [(container, domain, data)],
         "steps": {container: config}, "no_steps": [container]}

    A container whose related answer is None is in `related` as None, and a
    script or automation whose steps would not come is in `no_steps`; whoever
    asked decides what either means.
    """
    found: dict = {"related": {}, "entities": {}, "scopes": [], "unread": [],
                   "radio": [], "steps": {}, "no_steps": []}
    todo = list(dict.fromkeys(str(c).lower() for c in start))
    fresh = [e for e in dict.fromkeys(str(x).lower() for x in entities)
             if ID_RE.match(e)]
    asked: set = set()

    def reached(eids, via: str) -> list[str]:
        new = [e for e in dict.fromkeys(str(x).lower() for x in eids)
               if ID_RE.match(e) and e != via]
        for eid in new:
            found["entities"].setdefault(eid, via)
        return new

    for _ in range(MAX_ROUNDS):
        todo = [c for c in dict.fromkeys(todo) if c not in found["related"]]
        fresh = [e for e in dict.fromkeys(fresh) if e not in asked]
        if not (todo or fresh) or len(found["related"]) > MAX_CONTAINERS:
            break
        asks = [("related", c) for c in todo]
        asks += [("config", c) for c in todo
                 if c.split(".", 1)[0] in ("script", "automation")]
        asks += [("members", e) for e in fresh]
        asked.update(fresh)
        answers = dict(zip(asks, (yield asks)))
        next_todo: list = []
        next_fresh: list = []
        for container in todo:
            related = answers.get(("related", container))
            found["related"][container] = related
            config = answers.get(("config", container))
            own = related.get("entity") or [] if isinstance(related, dict) else []
            mentioned = reached(own, container)
            if not isinstance(config, dict):
                # A scene or a group, or a script whose steps would not come:
                # what it mentions is all there is to go on.
                if ("config", container) in answers:
                    found["no_steps"].append(container)
                next_fresh += mentioned
                continue
            found["steps"][container] = config
            steps = read(config)
            next_fresh += reached(steps["entities"], container)
            next_todo += steps["runs"]
            found["scopes"] += [(*scope, container)
                                for scope in steps["scopes"]]
            found["unread"] += [(container, d, why)
                                for d, why in steps["unread"]]
            found["radio"] += [(container, *sent) for sent in steps["radio"]]
        for eid in fresh:
            members = answers.get(("members", eid))
            kind = eid.split(".", 1)[0]
            # What a script, a scene or an automation acts on is asked above,
            # where it is run.
            if (members is None or None in members) and kind not in RUNS:
                found["unread"].append((eid, kind, "could not be read from "
                                                   "Home Assistant"))
            members = reached(members or (), eid)
            next_fresh += members
            # A group of scripts or scenes runs them.
            next_todo += [m for m in members
                          if m.split(".", 1)[0] in ("script", "scene")]
        todo, fresh = next_todo, next_fresh
    left = [c for c in dict.fromkeys(todo) if c not in found["related"]]
    if left:
        found["unread"].append((left[0], None, "is run by a script that runs "
                                               "a script too many times over "
                                               "to follow"))
    return found


def wants_halves(found: dict, patterns) -> bool:
    """Whether `protected_in` needs to be told which switches are shown as
    another device: a step that reaches lights it does not name may reach the
    one that is really the protected switch."""
    return any(domain and has_covered_half(f"{domain}.", patterns)
               for _what, domain, _why in found["unread"])


def protected_in(found: dict, patterns, is_protected, twins=None) -> str:
    """Why what `closure` found may not be reached while ``patterns`` is the
    protected list, or "". ``is_protected`` is the caller's own test and
    ``twins`` the other half of each switch shown as another device, read
    where `wants_halves` says so."""
    if not patterns:
        return ""
    for eid, via in found["entities"].items():
        if is_protected(eid):
            return f"{via} acts on {eid}, a protected entity"
    halves = {eid.split(".", 1)[0] for eid, others in (twins or {}).items()
              if any(is_protected(o) for o in others)}
    for what, domain, why in found["unread"]:
        if covered(domain, patterns) or domain in halves:
            return (f"{what} {why}, so it cannot be checked against the "
                    "protected list")
    return ""


__all__ = ["ANY_DOMAIN", "MAX_CONTAINERS", "MAX_ROUNDS", "OWN_KIND",
           "RADIO_DOMAINS", "RUNS", "SCRIPT_OWN_SERVICES", "acts_on",
           "closure", "containers", "could_hold", "covered", "has_covered_half",
           "is_a_sentence", "members_answer", "members_of", "protected_in",
           "radio_unsaid", "read", "templated", "untold", "wants_halves"]
