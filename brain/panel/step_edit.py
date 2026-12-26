"""One step of an automation changed, as a typed fix a check can offer.

A check that reads a failed run's trace knows exactly which step failed
and, often, why: the step calls an action Home Assistant no longer has,
or it sends a Z-Wave command to something that is not a Z-Wave device.
Its card used to say "Fix proposes the change that stops this error" and
leave a model to rediscover the step (#1683, #1686). Now the check states
the change itself — ``{"id", "path", "do", "drop"}`` on the row as
``step_edit`` — and the plan for it is built here, without a model, as the
one op the action gate already knows: ``edit_automation`` with the whole
new config (`plan_ops`). The diff and the replay are added by the server
exactly as for any other plan, and nothing changes until Apply.

Five changes, and nothing else:

* ``remove`` — take the step out;
* ``drop`` — take the named entities out of the step's targets (the step
  goes if none are left);
* ``carry_on`` — mark the step ``continue_on_error: true`` so the steps
  after it still run;
* ``disable`` — mark the step ``enabled: false``: it stays in the file,
  where the owner can still read what it was for, and never runs (the
  retirement for a step that can never work and is the only one left);
* ``hold`` — on a TRIGGER, not a step: add ``for: {seconds: N}`` to a
  state trigger, so a sensor that flickers into that state and straight
  back out no longer fires the automation.

Also here: which steps send an integration's own action to things that
integration does not control (`wrong_integration`), read off the entity
and device registries — asked of a check's automation and of a drafted or
accepted proposal alike, so the two cannot disagree.

Pure over a config dict; the caller reads the file.
"""
from __future__ import annotations

import copy
import re

import notify_kinds
import textclip

DOS = ("remove", "drop", "carry_on", "disable", "hold")
# The longest wait ``hold`` adds to a trigger: past this a light that
# should come on for a person in the room is late enough to be a fault of
# its own, and the edit is not offered.
MAX_HOLD_S = 60
_CONFIG_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_PATH_RE = re.compile(r"^[a-z_]+(?:/[a-z_0-9]+)*$")
_ENTITY_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
_SERVICE_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
_PLURAL_KEY = {"action": "actions", "actions": "action",
               "trigger": "triggers", "triggers": "trigger",
               "condition": "conditions", "conditions": "condition"}
MAX_DROP = 10


def clean(value) -> dict:
    """A stored ``step_edit``, normalised, or {} when it is not one."""
    if not isinstance(value, dict):
        return {}
    entry_id = str(value.get("id") or "")
    path = str(value.get("path") or "")
    do = str(value.get("do") or "")
    if (not _CONFIG_ID_RE.match(entry_id) or not _PATH_RE.match(path)
            or do not in DOS or not path.split("/")[-1].isdigit()):
        return {}
    if do == "hold":
        return _clean_hold(entry_id, path, value)
    if path.split("/")[0] in ("trigger", "triggers"):
        return {}
    # The step as the check saw it: the action it called and what it
    # targeted, re-checked before a plan is built from the edit.
    service = str(value.get("service") or "").strip().lower()
    if not _SERVICE_RE.match(service):
        return {}
    out = {"id": entry_id, "path": path, "do": do, "service": service}
    targets = [str(e) for e in value.get("targets") or []
               if isinstance(e, str) and _ENTITY_RE.match(e)][:MAX_DROP * 2]
    if targets:
        out["targets"] = targets
    if do == "drop":
        drop = [str(e) for e in value.get("drop") or []
                if isinstance(e, str) and _ENTITY_RE.match(e)][:MAX_DROP]
        if not drop:
            return {}
        out["drop"] = drop
    if do in ("drop", "disable"):
        # Targets the registry had no row for when the check wrote the edit
        # (#1832): re-read at plan time by `still_foreign`.
        gone = [str(e) for e in value.get("gone") or []
                if isinstance(e, str) and _ENTITY_RE.match(e)][:MAX_DROP]
        if gone:
            out["gone"] = gone
    return out


def _clean_hold(entry_id: str, path: str, value: dict) -> dict:
    """A ``hold`` edit: a state trigger on one entity, the state it waits
    for, and the seconds to add — or {}."""
    if path.split("/")[0] not in ("trigger", "triggers") \
            or path.count("/") != 1:
        return {}
    entity = str(value.get("entity") or "")
    to = str(value.get("to") or "")
    try:
        seconds = int(value.get("seconds"))
    except (TypeError, ValueError):
        return {}
    if not _ENTITY_RE.match(entity) or not re.fullmatch(r"[a-z_]{1,32}", to) \
            or not 1 <= seconds <= MAX_HOLD_S:
        return {}
    return {"id": entry_id, "path": path, "do": "hold", "entity": entity,
            "to": to, "seconds": seconds}


def _trigger_entities(trig: dict) -> list[str]:
    ids = trig.get("entity_id")
    ids = [ids] if isinstance(ids, str) else list(ids or [])
    return [str(e) for e in ids]


# What an automation given a `hold` may act on: things whose late or missed
# answer costs a light, a fan or a song. Anything else — a lock, an alarm,
# a siren, a valve, a cover, a script or scene whose actions this cannot
# see, a device action, an area or device target — and the wait is not
# offered: a delay on a security or safety response is not a tidy-up.
# Not `switch`: a switch may be a siren, a valve's relay or a pump, and
# what it is cannot be read from the config.
HOLD_DOMAINS = frozenset({"light", "fan", "input_boolean", "media_player"})
# Actions that act on nothing in the house.
HOLD_TARGETLESS = frozenset({"notify", "persistent_notification"})
# Steps that only wait, decide or name values.
_HOLD_FLOW_KEYS = frozenset({"delay", "wait_template", "wait_for_trigger",
                             "condition", "variables", "stop", "choose",
                             "if", "sequence", "parallel", "alias",
                             "enabled", "continue_on_error", "then", "else",
                             "default", "conditions", "timeout"})
_SCOPE_KEYS = ("area_id", "device_id", "label_id", "floor_id")


# An entity of a hold domain that is really a switch underneath: Home
# Assistant's "Change device type of a switch" wraps a switch (a siren's
# relay as well as a lamp's) as a light or a fan, and what the switch is
# cannot be read from the config, so it is judged as the switch it wraps.
WRAPPER_PLATFORMS = frozenset({"switch_as_x"})
# Steps that tell somebody: a notification, or a speaker announcing.
_TELLING_DOMAINS = frozenset({"notify", "tts", "assist_satellite"})
# What makes an automation a guard rather than a convenience: its trigger
# or a condition reads an alarm panel, where somebody is (a person, a
# tracker, a zone), or an alarm panel's or a presence entity's own state
# words (Home Assistant's closed vocabularies for those).
_GUARD_DOMAINS = frozenset({"alarm_control_panel", "person",
                            "device_tracker", "zone"})
_GUARD_STATES = frozenset({"armed_away", "armed_home", "armed_night",
                           "armed_vacation", "armed_custom_bypass",
                           "arming", "triggered", "pending", "away",
                           "not_home"})


def _tells(steps) -> bool:
    for _path, step in steps:
        service = str(step.get("action") or step.get("service") or "")
        domain = notify_kinds.acts_in(service)
        data = step.get("data") if isinstance(step.get("data"), dict) else {}
        if domain in _TELLING_DOMAINS or data.get("announce") is True:
            return True
    return False


def _guard_words(node) -> bool:
    """Whether a trigger or condition (any depth) reads an alarm panel or
    somebody's whereabouts."""
    if isinstance(node, list):
        return any(_guard_words(n) for n in node)
    if not isinstance(node, dict):
        return False
    kind = str(node.get("condition") or node.get("trigger")
               or node.get("platform") or "").lower()
    if kind == "zone":
        return True
    for key in ("entity_id", "zone"):
        if any(e.partition(".")[0] in _GUARD_DOMAINS
               for e in _ids(node.get(key))):
            return True
    for key in ("state", "to", "from"):
        vals = node.get(key)
        vals = [vals] if isinstance(vals, str) else list(vals or []) \
            if isinstance(vals, list) else []
        if any(str(v).lower() in _GUARD_STATES for v in vals):
            return True
    return any(_guard_words(v) for k, v in node.items()
               if k in ("conditions", "condition", "triggers", "trigger",
                        "if", "options", "choose")
               and isinstance(v, (list, dict)))


def guards(config) -> bool:
    """An automation that tells somebody (a notification, an announcement)
    when an alarm mode or somebody's whereabouts is part of its trigger or
    conditions: a security response, which a wait must never delay."""
    if not isinstance(config, dict):
        return False
    key = "actions" if "actions" in config else "action"
    steps = list(_walk_steps(config.get(key), key))
    if not _tells(steps):
        return False
    heads = [config.get(k) for k in ("triggers", "trigger", "conditions",
                                     "condition")]
    heads += [step.get(k) for _p, step in steps
              for k in ("if", "conditions", "condition")
              if k in step and isinstance(step.get(k), (list, dict))]
    heads += [opt.get("conditions") for _p, step in steps
              for opt in (step.get("choose") or [])
              if isinstance(step.get("choose"), list) and isinstance(opt, dict)]
    return any(_guard_words(h) for h in heads)


def hold_safe(config, maps: dict | None = None) -> bool:
    """Whether every step of an automation acts only on what a `hold` may
    delay (`HOLD_DOMAINS`, or a notification). Unknown is unsafe: a step
    this cannot read, a template, a scope target, a script, a scene. With
    the registries (`registry_maps`), an entity that wraps a switch
    (`WRAPPER_PLATFORMS`) is refused as the switch would be. An automation
    that tells somebody about an alarm mode or an absence (`guards`) is
    never given a wait."""
    if not isinstance(config, dict):
        return False
    key = "actions" if "actions" in config else "action"
    steps = list(_walk_steps(config.get(key), key))
    if not steps or guards(config):
        return False
    platform = (maps or {}).get("platform") or {}
    for _path, step in steps:
        service = str(step.get("action") or step.get("service") or "")
        if not service:
            if "device_id" in step or "scene" in step or "event" in step \
                    or not set(step) <= _HOLD_FLOW_KEYS:
                return False
            if "repeat" in step:
                return False
            continue
        domain = notify_kinds.acts_in(service)
        if "{" in service:
            return False
        if domain in HOLD_TARGETLESS:
            continue
        if domain not in HOLD_DOMAINS:
            return False
        ids: list[str] = []
        for holder in (step.get("target"), step.get("data"), step):
            if not isinstance(holder, dict):
                continue
            if any(holder.get(k) for k in _SCOPE_KEYS):
                return False
            ids += _ids(holder.get("entity_id"))
        if not ids or any("{" in e or e.partition(".")[0] not in HOLD_DOMAINS
                          or platform.get(e) in WRAPPER_PLATFORMS
                          for e in ids):
            return False
    return True


def _apply_hold(new: dict, edit: dict, maps: dict | None = None
                ) -> dict | None:
    """``new`` with the trigger's ``for:`` added, or None when the trigger
    at the path is no longer a state trigger on that one entity going to
    that state with no wait of its own."""
    parent, i = _parent(new, edit["path"])
    if parent is None or not isinstance(parent[i], dict):
        return None
    trig = parent[i]
    # Never a wait on an automation that may act on a lock, an alarm, a
    # siren, a valve, a cover, or anything this cannot read.
    if not hold_safe(new, maps):
        return None
    # Registries asked for and unread: whether a light wraps a switch
    # cannot be known, and unknown is unsafe.
    if maps is not None and not maps.get("platform"):
        return None
    kind = str(trig.get("trigger") or trig.get("platform") or "").lower()
    if kind != "state" or _trigger_entities(trig) != [edit["entity"]]:
        return None
    if str(trig.get("to") or "").lower() != edit["to"] or "for" in trig:
        return None
    trig["for"] = {"seconds": edit["seconds"]}
    return new


def _parent(cfg, path: str):
    """(the list holding the step, its index) or (None, -1)."""
    parts = [p for p in path.split("/") if p]
    node = cfg
    for part in parts[:-1]:
        if part.isdigit():
            i = int(part)
            if isinstance(node, list) and i < len(node):
                node = node[i]
            elif isinstance(node, dict) and i == 0:
                continue
            else:
                return None, -1
        elif isinstance(node, dict):
            key = part if part in node else _PLURAL_KEY.get(part)
            if key not in node:
                return None, -1
            if isinstance(node[key], dict):
                node[key] = [node[key]]   # a single step written bare
            node = node[key]
        else:
            return None, -1
    i = int(parts[-1])
    if not isinstance(node, list) or i >= len(node):
        return None, -1
    return node, i


def _drop_from(step: dict, drop: set[str]) -> bool:
    """Take ``drop`` out of every place the step names entities; True when
    something is left to act on."""
    left = False
    for holder in (step.get("target"), step.get("data"), step):
        if not isinstance(holder, dict) or "entity_id" not in holder:
            continue
        ids = holder["entity_id"]
        ids = [ids] if isinstance(ids, str) else list(ids or [])
        kept = [e for e in ids if e not in drop]
        if kept:
            holder["entity_id"] = kept if len(kept) > 1 else kept[0]
            left = True
        else:
            holder.pop("entity_id", None)
    return left


def _targets(step: dict) -> set[str]:
    out: set[str] = set()
    for holder in (step.get("target"), step.get("data"), step):
        if isinstance(holder, dict):
            ids = holder.get("entity_id")
            out |= {ids} if isinstance(ids, str) else {
                e for e in ids or [] if isinstance(e, str)}
    return out


def apply(config: dict, edit: dict, services=None,
          maps: dict | None = None) -> dict | None:
    """``config`` with the edit made, or None when the step at the path is
    no longer the one the edit was written for (another action, other
    targets, or — for ``remove`` — an action Home Assistant has again, or
    ``services`` unknown), or the result would leave no action."""
    edit = clean(edit)
    if not edit or not isinstance(config, dict):
        return None
    new = copy.deepcopy(config)
    if edit["do"] == "hold":
        return _apply_hold(new, edit, maps)
    parent, i = _parent(new, edit["path"])
    if parent is None or not isinstance(parent[i], dict):
        return None
    step = parent[i]
    service = str(step.get("action") or step.get("service") or "").strip().lower()
    if service != edit["service"]:
        return None
    if edit.get("targets") and _targets(step) != set(edit["targets"]):
        return None
    if edit["do"] == "drop" and not set(edit["drop"]) <= _targets(step):
        return None
    if edit["do"] == "remove":
        known = {str(x).lower() for x in services or ()}
        if not known or service in known:
            return None
    if edit["do"] == "carry_on":
        if step.get("continue_on_error") is True:
            return None
        step["continue_on_error"] = True
    elif edit["do"] == "disable":
        if step.get("enabled") is False:
            return None
        step["enabled"] = False
    elif edit["do"] == "drop":
        if "." not in service:
            return None
        if not _drop_from(step, set(edit["drop"])):
            del parent[i]
    else:
        del parent[i]
    if not (new.get("action") or new.get("actions")):
        return None
    return new


def still_foreign(edit: dict, config: dict, maps) -> bool:
    """For a `drop` or `disable` written because the step's targets were
    not its integration's: whether the registries still say so now. False
    when ``maps`` is falsy (could not look) — a step that became valid
    must not be switched off on an old reading."""
    edit = clean(edit)
    if not edit or edit["do"] not in ("drop", "disable"):
        return True
    if not maps:
        return False
    parent, i = _parent(copy.deepcopy(config), edit["path"])
    if parent is None:
        return False
    found = strangers(parent[i], maps)
    # A target the check found with no registry row (#1832) is still one
    # while the registry has none for it now; one that came back is not.
    registered = set(maps.get("names") or ())
    gone = {e for e in edit.get("gone") or () if e not in registered}
    foreign = set(found.get("entities") or ()) | gone
    if not foreign and not found:
        return False
    if edit["do"] == "drop":
        return set(edit["drop"]) <= foreign
    if found.get("all"):
        return True
    targets = _targets(parent[i]) if isinstance(parent[i], dict) else set()
    return bool(gone) and bool(targets) and targets <= foreign and not any(
        _ids(holder.get("device_id")) for holder in (
            parent[i].get("target"), parent[i].get("data"), parent[i])
        if isinstance(holder, dict))


def plan(edit: dict, config: dict, said: str, services=None,
         maps=None) -> dict | None:
    """The plan a press on the card's button stores: one `edit_automation`
    op with the new config, the household's sentence as its one step,
    validated by the same `plan_ops.clean_ops` a model's plan is. None when
    the edit no longer applies or the op is refused (then a model plans as
    before)."""
    import plan_ops  # noqa: PLC0415 — the one validator of an op

    edit = clean(edit)
    # A registry-based edit is re-read against the registries now, when the
    # caller passes them (`None`: not asked, as before).
    if maps is not None and not still_foreign(edit, config, maps):
        return None
    new = apply(config, edit, services, maps)
    if new is None:
        return None
    try:
        ops = plan_ops.clean_ops([{"op": "edit_automation", "id": edit["id"],
                                   "new_config": new}])
    except plan_ops.Refused:
        return None
    return {
        "can_fix": True, "needs_you": False,
        "steps": [said],
        "summary": said,
        "risk": RISKS.get(edit["do"], RISKS["remove"]),
        "ops": ops,
    }


RISKS = {
    "remove": ("The automation stops doing that step; everything else in "
               "it runs as before. Undo puts the old version back."),
    "carry_on": ("A failure at that step is no longer reported as the "
                 "automation failing. Undo puts the old version back."),
    "disable": ("That step stays in the automation, switched off, so it "
                "never runs; everything else runs as before. Undo puts the "
                "old version back."),
    "hold": ("The automation now reacts only once the sensor has stayed "
             "that way for the wait, so it also answers a real change that "
             "much later. Undo puts the old version back."),
}


# ---------------------------------------------------------------------------
# An integration's own action sent to something it does not control
# ---------------------------------------------------------------------------

# Integrations whose actions act only on their own devices, named even on
# a house where nothing of theirs is registered: a drafted automation can
# name one all the same.
HUB_DOMAINS = frozenset({"zwave_js", "zha", "matter"})
# Actions any entity takes, whichever integration provides it.
ANY_ENTITY_DOMAINS = frozenset({"homeassistant"})
_STEP_KEYS = ("then", "else", "sequence", "default", "parallel")


def registry_maps(entities, devices) -> dict:
    """The registries as this module reads them: each entity's integration
    (``platform``) and device, and each device's integrations (the domains
    of its ``identifiers`` and of the entities on it)."""
    platform: dict[str, str] = {}
    device_of: dict[str, str] = {}
    by_device: dict[str, set[str]] = {}
    names: dict[str, str] = {}
    for row in entities or ():
        if not isinstance(row, dict) or not row.get("entity_id"):
            continue
        eid = str(row["entity_id"])
        names[eid] = str(row.get("name") or row.get("original_name") or "")
        plat = str(row.get("platform") or "")
        if plat:
            platform[eid] = plat
        if row.get("device_id"):
            device_of[eid] = str(row["device_id"])
            if plat:
                by_device.setdefault(str(row["device_id"]), set()).add(plat)
    for dev in devices or ():
        if not isinstance(dev, dict) or not dev.get("id"):
            continue
        for ident in dev.get("identifiers") or ():
            if isinstance(ident, (list, tuple)) and ident and ident[0]:
                by_device.setdefault(str(dev["id"]), set()).add(str(ident[0]))
    return {"platform": platform, "device_of": device_of,
            "device_integrations": by_device, "names": names}


def _ids(value) -> list[str]:
    value = [value] if isinstance(value, str) else value
    return [str(v) for v in value or () if isinstance(v, str)]


def strangers(step, maps: dict) -> dict:
    """What one step sends its integration's own action to that the
    integration does not control: ``{"service", "integration",
    "entities", "devices", "targets"}``, or {} when the step is fine or
    cannot be told (a template, an action every entity takes, an entity
    or device the registry does not know).

    An entity is the integration's when its ``platform`` is, its own domain
    is the action's (``light.turn_on`` on a light, whatever provides it),
    or its device is one of the integration's; a device when one of its
    identifiers or entities is the integration's."""
    if not isinstance(step, dict):
        return {}
    service = str(step.get("action") or step.get("service") or "").strip().lower()
    domain = service.partition(".")[0]
    if "." not in service or "{" in service or domain in ANY_ENTITY_DOMAINS:
        return {}
    platform = maps.get("platform") or {}
    by_device = maps.get("device_integrations") or {}
    integrations = set(platform.values()) | {
        d for doms in by_device.values() for d in doms}
    if domain not in integrations and domain not in HUB_DOMAINS:
        return {}
    entities: list[str] = []
    devices: list[str] = []
    for holder in (step.get("target"), step.get("data"), step):
        if not isinstance(holder, dict):
            continue
        entities += _ids(holder.get("entity_id"))
        devices += _ids(holder.get("device_id"))
    if any("{" in x for x in entities + devices):
        return {}
    entities = list(dict.fromkeys(e for e in entities if "." in e))
    devices = list(dict.fromkeys(devices))
    device_of = maps.get("device_of") or {}

    def foreign_entity(eid: str) -> bool:
        plat = platform.get(eid)
        if not plat or eid.partition(".")[0] == domain or plat == domain:
            return False
        return domain not in by_device.get(device_of.get(eid, ""), set())

    def foreign_device(did: str) -> bool:
        known = by_device.get(did)
        return bool(known) and domain not in known

    bad_e = [e for e in entities if foreign_entity(e)]
    bad_d = [d for d in devices if foreign_device(d)]
    if not bad_e and not bad_d:
        return {}
    return {"service": service, "integration": domain, "entities": bad_e,
            "devices": bad_d, "targets": entities,
            "all": len(bad_e) == len(entities) and len(bad_d) == len(devices)}


def _walk_steps(steps, path: str):
    """(path, step) for every action step under ``steps``, nested ones
    (choose, if/then/else, sequence, parallel, repeat) included, in the
    path shape a trace and `_parent` use."""
    if isinstance(steps, dict):
        steps = [steps]
    if not isinstance(steps, list):
        return
    for i, step in enumerate(steps):
        here = f"{path}/{i}"
        if not isinstance(step, dict) or step.get("enabled") is False:
            continue   # a step switched off never runs, nor what it holds
        yield here, step
        for key in _STEP_KEYS:
            if key in step:
                yield from _walk_steps(step[key], f"{here}/{key}")
        for j, option in enumerate(step.get("choose") or ()
                                   if isinstance(step.get("choose"), list)
                                   else ()):
            if isinstance(option, dict):
                yield from _walk_steps(option.get("sequence"),
                                       f"{here}/choose/{j}/sequence")
        repeat = step.get("repeat")
        if isinstance(repeat, dict):
            yield from _walk_steps(repeat.get("sequence"),
                                   f"{here}/repeat/sequence")


def wrong_integration(config, maps: dict) -> list[dict]:
    """Every step of an automation that sends an integration's own action
    to something that integration does not control, each as `strangers`
    gives it plus its ``path``. A step switched off is not asked: it never
    runs."""
    if not isinstance(config, dict):
        return []
    key = "actions" if "actions" in config else "action"
    out = []
    for path, step in _walk_steps(config.get(key), key):
        found = strangers(step, maps)
        if found:
            out.append({**found, "path": path})
    return out


def _spelled(domain: str) -> str:
    known = {"zwave_js": "Z-Wave", "zha": "Zigbee (ZHA)", "matter": "Matter"}
    return known.get(domain) or " ".join(
        w[:1].upper() + w[1:] for w in domain.split("_") if w)


def refusal(config, maps: dict) -> str:
    """Why brAIn will not offer or write an automation, in one sentence,
    when one of its steps sends an integration's action to something that
    integration does not control; "" when none does. The registry's name
    for each thing, else its id's words, never the id itself."""
    found = wrong_integration(config, maps)
    if not found:
        return ""
    first = found[0]
    names = maps.get("names") or {}
    platform = maps.get("platform") or {}
    who = [names.get(e) or e.partition(".")[2].replace("_", " ")
           for e in first["entities"]] or ["a device"]
    hub = _spelled(first["integration"])
    through = sorted({_spelled(platform[e]) for e in first["entities"]
                      if platform.get(e)})
    plural = len(who) > 1
    return (f"it would send a {hub} command to {', '.join(who[:3])}, "
            f"which {'are' if plural else 'is'} not "
            f"{'' if plural else 'a '}{hub} device{'s' if plural else ''}"
            + (f" ({'they are' if plural else 'it is'} connected through "
               f"{' and '.join(through)})" if through else "")
            + ", so that step could never work. Ask for it again naming "
            "an action that device's own integration provides")


def top_level_steps(config) -> int:
    """How many steps an automation's action list holds at its top level."""
    steps = (config or {}).get("actions", (config or {}).get("action"))
    if isinstance(steps, dict):
        return 1
    return len(steps) if isinstance(steps, list) else 0


def clean_choices(value, max_label: int, max_change: int) -> list[dict]:
    """A check's two answers to a change it found (#1838: "Yes, use it" /
    "No, remove"), each a button's words and the change its press puts in
    the Fix box: exactly two well-formed ones, or []."""
    if not isinstance(value, list) or len(value) != 2:
        return []
    out = []
    for item in value:
        if not isinstance(item, dict):
            return []
        label = " ".join(str(item.get("label") or "").split())
        change = " ".join(str(item.get("change") or "").split())
        if not label or not change:
            return []
        out.append({"label": textclip.clip(label, max_label),
                    "change": textclip.shorten(change, max_change)})
    return out
