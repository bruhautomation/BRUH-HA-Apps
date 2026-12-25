"""Automation, script and scene checks.

What breaks an automation, in the order people hit it: it names something
that is gone, it calls a service that is gone, it errors when it runs, it
runs and never gets past its own condition, it fights itself over `mode:
single`, it was switched off to debug and forgotten, it never fires at all,
or it is a copy of another one.

All of these read the config files (``automations.yaml`` and friends), the
entity registry, the automation entities' state and the traces Home
Assistant is holding right now (``trace/list`` over the WebSocket — see
``snapshot.live_traces``). None of them need the model.
"""
from __future__ import annotations

import json
import logging
import os
import re

import finding_words
import house_words
import notify_kinds
import numfmt
import step_edit

from ._util import (_DOMAIN_NOUN, DAY, House, age_days, domain_of, entity_list,
                    evidence_for, join_names, listify, merged_names,
                    target_offline_error,
                    parse_ts, spell_integration, state_words, walk,
                    when)

log = logging.getLogger("brain.checks.automations")

# An automation is "old enough to have fired" after this long. Younger ones
# are still being written.
NEVER_FIRED_DAYS = 30
FORGOTTEN_OFF_DAYS = 30
# Traces the store keeps per automation is small (5 by default), so these
# thresholds are about the *shape* of the recent history, not a census.
CONDITION_MIN_RUNS = 3
ALREADY_RUNNING_MIN = 3
# How long a trigger entity has to have been unavailable before the
# automation it belongs to counts as broken rather than restarting.
TRIGGER_DEAD_DAYS = 2
# Past this long offline a trigger's device is read as out of use rather
# than broken (`trigger_unavailable`): a remote nobody has missed for a
# month is a tidy-up to offer, not a fault to fix.
TRIGGER_RETIRED_DAYS = 30
# Trigger kinds that legitimately go months without firing.
RARE_TRIGGERS = frozenset({"event", "webhook", "tag", "homeassistant", "mqtt",
                           "persistent_notification", "conversation"})


def _automations(house: House) -> list[dict]:
    out = []
    for cfg in house.snap.get("automations") or []:
        if not isinstance(cfg, dict):
            continue
        cid = str(cfg.get("id") or "")
        entity_id = house.automation_entity(cid) if cid else ""
        alias = str(cfg.get("alias") or entity_id or cid or "an automation")
        out.append({"config": cfg, "id": cid, "entity_id": entity_id,
                    "alias": alias})
    return out


def _scripts(house: House) -> list[dict]:
    out = []
    scripts = house.snap.get("scripts") or {}
    if isinstance(scripts, dict):
        for key, cfg in scripts.items():
            if isinstance(cfg, dict):
                out.append({"config": cfg, "id": str(key),
                            "entity_id": f"script.{key}",
                            "alias": str(cfg.get("alias") or key)})
    return out


def _scenes(house: House) -> list[dict]:
    out = []
    for cfg in house.snap.get("scenes") or []:
        if isinstance(cfg, dict):
            name = str(cfg.get("name") or cfg.get("id") or "a scene")
            out.append({"config": cfg, "id": str(cfg.get("id") or ""),
                        "entity_id": "", "alias": name})
    return out


def _named(given, entity_id: str, house: House) -> str:
    """The miner's name for an entity unless it is only the id again."""
    given = str(given or "")
    return given if given and given != entity_id else house.name(entity_id)


def _sentence(text: str) -> str:
    """``text`` with its first letter capitalised: a label can open one."""
    return text[:1].upper() + text[1:]


def _label(kind: str, item: dict) -> str:
    return f"{kind} '{item['alias']}'"


# ---------------------------------------------------------------------------
# auto.dead_ref — names an entity that does not exist
# ---------------------------------------------------------------------------

# A script's `fields:` describe what a caller may pass, and the `example`
# and `default` a field carries are documentation and a fallback for the
# caller's input — `example: sensor.<prefix>` is a placeholder, never an
# entity the script reaches. `selector` only filters a picker. A dead id
# there is not "refers to entities that do not exist".
_FIELD_HINT_KEYS = ("example", "default", "selector")


def _without_field_hints(config: dict) -> dict:
    fields = config.get("fields")
    if not isinstance(fields, dict):
        return config
    trimmed = {}
    for name, spec in fields.items():
        trimmed[name] = ({k: v for k, v in spec.items()
                          if k not in _FIELD_HINT_KEYS}
                         if isinstance(spec, dict) else spec)
    return {**config, "fields": trimmed}


def _disabled(node) -> bool:
    # Only a literal false: `enabled` may also be a template, which is
    # decided at run time and so may still run.
    return isinstance(node, dict) and node.get("enabled") is False


def _enabled_only(obj):
    """The config with every step marked `enabled: false` taken out.

    A disabled trigger, condition or action never runs, so a missing
    entity inside one cannot fail — and neither can anything nested in
    it (a disabled `choose` takes its branches with it).
    """
    if isinstance(obj, dict):
        return {k: _enabled_only(v) for k, v in obj.items()
                if not _disabled(v)}
    if isinstance(obj, list):
        return [_enabled_only(v) for v in obj if not _disabled(v)]
    return obj


_SCENE_ID_RE = re.compile(r"[a-z0-9_]+")


def _created_scenes(config) -> set[str]:
    """`scene.<id>` for every `scene.create` this config makes itself.

    `scene.create` with `scene_id: x` makes `scene.x` at run time, so an
    automation that snapshots a room and later restores it names a scene
    that exists only while it runs — not a dead reference. A templated id
    is not read: what it renders to cannot be known here.
    """
    made: set[str] = set()
    for node in walk(config):
        if not isinstance(node, dict):
            continue
        if (node.get("action") or node.get("service")) != "scene.create":
            continue
        scene_id = node.get("scene_id")
        for key in ("data", "data_template"):
            data = node.get(key)
            if isinstance(data, dict) and "scene_id" in data:
                scene_id = data["scene_id"]
        if isinstance(scene_id, str) and _SCENE_ID_RE.fullmatch(scene_id):
            made.add(f"scene.{scene_id}")
    return made


def _dead_ref_fix(house: House, dead: list[str], refs
                  ) -> tuple[str, str, list[dict]]:
    """(the change for an automation naming missing entities, the sentences
    of what brAIn read about each replacement, the two answers when one was
    found). The entity that replaced each one is named (`dashboards.
    replacement`) with the evidence for and against it in the detail
    (`dashboards.match_words`), or that nothing did and the reference goes
    — never "point it at the entity that replaced it" left for the owner
    to work out (#1668), and never the guess handed back (#1838). The
    change says only what to do (#1845)."""
    from .dashboards import choices, match_words, replacement  # noqa: PLC0415 — a sibling check

    found = {ref: replacement(house, ref, refs) for ref in dead}
    swap = [(r, *found[r]) for r in dead if found[r][0]]
    gone = [house.label(r) for r in dead if not found[r][0]]
    steps = []
    if swap:
        steps.append("Use " + join_names(
            [f"{house.shown_name(new)} in place of {house.label(r)}"
             for r, new, _ in swap], limit=3, budget=300))
    if gone:
        steps.append(("and take out " if steps else "Take out ")
                     + join_names(gone, limit=4))
    fix = ", ".join(steps) + "."
    only = len(dead) == 1
    found_words = [match_words(house, r, new, how, only)
                   for r, new, how in swap[:3]]
    if gone:
        found_words.append("Nothing in the house replaced "
                           + ("it" if only else join_names(gone, limit=4))
                           + ".")
    offered = (choices(fix, "Take out " + join_names(
        [house.label(r) for r in dead], limit=4) + ".", len(swap) > 1)
        if swap else [])
    return fix, " ".join(found_words), offered


def dead_ref(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    out = []
    for kind, items in (("Automation", _automations(house)),
                        ("Script", _scripts(house)),
                        ("Scene", _scenes(house))):
        for item in items:
            config = (_without_field_hints(item["config"]) if kind == "Script"
                      else item["config"])
            config = _enabled_only(config)
            refs = house.entity_refs(config)
            # An automation's own entity id can appear inside its config
            # (a "disable myself" action); that is not a dead reference.
            refs.discard(item["entity_id"])
            refs -= _created_scenes(config)
            dead = sorted(r for r in refs if not house.exists(r))
            if not dead:
                continue
            subject = item["entity_id"] or dead[0]
            if not house.should_report(subject, "auto.dead_ref"):
                continue
            fix, found, offered = _dead_ref_fix(house, dead, refs)
            detail = ("Missing: " + entity_list(house, dead) + ". "
                      + ("It cannot work as written." if kind != "Scene"
                         else "Those parts of the scene do nothing."))
            row = {
                "text": f"{_label(kind, item)} refers to entities that do "
                        "not exist",
                # Compared from pass to pass (`names_moved`): as it was.
                "detail": detail,
                # What the household reads: the same, then what brAIn read
                # about each replacement (#1838).
                "shown_detail": f"{detail} {found}".strip(),
                "fix": fix,
                "severity": "serious" if kind != "Scene" else "warning",
                "fixable": True,
                "entity_id": subject,
                "evidence": evidence_for(dead, "no longer exists"),
                "items": dead,
            }
            if offered:
                row["fix_choices"] = offered
            out.append(row)
    return out


# ---------------------------------------------------------------------------
# auto.dead_target — targets a device, area, floor or label that is gone
# ---------------------------------------------------------------------------

# Where a step names what it acts on besides entities: an action's
# `target:`/`data:`, and a device trigger, condition or action's own
# `device_id`. Deleting a device, area, floor or label leaves these behind,
# and Home Assistant runs the step against nothing without a word.
_TARGET_KINDS = (("device_id", "device"), ("area_id", "area"),
                 ("floor_id", "floor"), ("label_id", "label"))
_TARGET_WORDS = {"device": ("a device", "devices"), "area": ("an area", "areas"),
                 "floor": ("a floor", "floors"), "label": ("a label", "labels")}


def _registry_targets(config) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {kind: set() for _, kind in _TARGET_KINDS}
    for node in walk(config):
        if not isinstance(node, dict):
            continue
        for key, kind in _TARGET_KINDS:
            for value in listify(node.get(key)):
                # A template is decided at run time; "all"/"none" are words.
                if (isinstance(value, str) and value and "{" not in value
                        and value not in ("all", "none")):
                    found[kind].add(value)
    return found


def _known_targets(house: House) -> dict[str, set[str] | None]:
    """The ids that exist, by kind, or None for a list the snapshot could
    not read (then nothing of that kind is called missing)."""
    snap = house.snap
    return {
        "device": set(house.devices),
        "area": set(house.areas),
        "floor": ({f.get("floor_id") for f in snap.get("floors") or []
                   if isinstance(f, dict)} if snap.get("floors_read") else None),
        "label": ({lb.get("label_id") for lb in snap.get("labels") or []
                   if isinstance(lb, dict)} if snap.get("labels_read") else None),
    }


def dead_target(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    known = _known_targets(house)
    out = []
    for kind, items in (("Automation", _automations(house)),
                        ("Script", _scripts(house))):
        for item in items:
            config = (_without_field_hints(item["config"]) if kind == "Script"
                      else item["config"])
            targets = _registry_targets(_enabled_only(config))
            missing = {k: sorted(ids - known[k]) for k, ids in targets.items()
                       if known.get(k) is not None and ids - known[k]}
            if not missing:
                continue
            subject = item["entity_id"]
            if not subject or not house.should_report(subject, "auto.dead_target"):
                continue
            kinds = [k for _, k in _TARGET_KINDS if k in missing]
            words = [(_TARGET_WORDS[k][0] if len(missing[k]) == 1
                      else f"{len(missing[k])} {_TARGET_WORDS[k][1]}") for k in kinds]
            ids = [i for k in kinds for i in missing[k]]
            what = (", ".join(words[:-1]) + " and " + words[-1]) if len(words) > 1 else words[0]
            out.append({
                "text": f"{_label(kind, item)} targets "
                        + ("something" if len(ids) == 1 else "things")
                        + " that no longer exist",
                "detail": f"It names {what} that Home Assistant no longer has, "
                          "so those steps act on nothing and say nothing.",
                "fix": "Open it and pick the device, area, floor or label it should "
                       "use now, or take those steps out.",
                "severity": "serious",
                "fixable": True,
                "entity_id": subject,
                "evidence": [{"entity": subject, "value": f"missing {k}: {i}", "when": ""}
                             for k in kinds for i in missing[k]][:8],
                "items": ids,
            })
    return out


# ---------------------------------------------------------------------------
# auto.dead_service — calls a service that is not registered
# ---------------------------------------------------------------------------

def _service_calls(config) -> set[str]:
    calls: set[str] = set()
    for node in walk(config):
        if not isinstance(node, dict):
            continue
        for key in ("service", "action"):
            val = node.get(key)
            if isinstance(val, str) and "." in val and "{" not in val:
                calls.add(val.strip().lower())
    return calls


# What makes one live action the closest to a missing one (#1757): the
# ratio of the action names' own words, and a lead over the next closest, so
# two near-equal candidates name neither (the dashboards' `replacement`
# rule, with a lower floor because an action's name is a verb or two).
ACTION_RATIO = 0.6
ACTION_MARGIN = 0.05
ACTION_ID_RATIO = 0.85


def closest_action(service: str, services, domains=None) -> str:
    """The one action Home Assistant has now that most likely stands in for
    ``service``, or "" when none is close (#1757). Read off the live action
    list only, in order: a mobile-app notify action when the house has
    exactly one (a phone replaced), else the closest action of the same
    integration (or of ``domains``, the integrations of the step's own
    targets, for an action sent to another integration's device), else,
    when that integration has no actions at all, the clearly closest
    action id in the house (a misspelt integration). Never ``service``
    itself."""
    import difflib  # noqa: PLC0415 — only a missing action needs it

    service = str(service or "").strip().lower()
    domain, _, verb = service.partition(".")
    live = sorted(str(x).lower() for x in services or () if "." in str(x))
    live = [x for x in live if x != service]
    if domain == "notify" and verb.startswith("mobile_app_"):
        phones = [x for x in live if x.startswith("notify.mobile_app_")]
        if len(phones) == 1:
            return phones[0]

    def best(target: str, pool: list[str], floor: float, key) -> str:
        scored = sorted(((difflib.SequenceMatcher(None, target, key(c))
                          .ratio(), c) for c in pool), reverse=True)
        if not scored or scored[0][0] < floor:
            return ""
        if len(scored) > 1 and scored[0][0] - scored[1][0] < ACTION_MARGIN:
            return ""
        return scored[0][1]

    homes = [d for d in (domains or [domain]) if d]
    pool = [x for x in live if x.partition(".")[0] in homes]
    if pool:
        return best(verb, pool, ACTION_RATIO, lambda c: c.partition(".")[2])
    if domains:
        return ""
    return best(service, live, ACTION_ID_RATIO, lambda c: c)


def _steps_calling(config: dict, service: str) -> list[tuple[int, bool, dict]]:
    """Every step of an automation's or script's actions that calls
    ``service``: ``(top-level step index, is that step itself, the step)``,
    so a card can name the step a person counts to. A step that is switched
    off is counted and never named."""
    steps = config.get("actions", config.get("action",
                                             config.get("sequence")))
    steps = [steps] if isinstance(steps, dict) else steps
    if not isinstance(steps, list):
        return []
    out = []
    for i, step in enumerate(steps):
        if _disabled(step):
            continue
        step = _enabled_only(step)
        for node in walk(step):
            if isinstance(node, dict) and str(
                    node.get("action") or node.get("service") or ""
            ).strip().lower() == service:
                out.append((i, node is step, node))
    return out


def missing_action_words(house: House, config: dict, service: str,
                         services) -> dict:
    """What a card says about one action Home Assistant does not have
    (#1757): ``{"step", "said", "replacement"}``. The step is named the way
    a person finds it in the editor ("step 3, which would turn on the
    porch light"), the action exactly as written, and one replacement off
    the live action list, or plainly that nothing is close."""
    calls = _steps_calling(config or {}, service)
    doing = ""
    if len(calls) == 1:
        i, itself, node = calls[0]
        doing = _doing(house, node)
        step = (f"step {i + 1}" if itself else f"a step inside step {i + 1}")
    elif calls:
        step = "steps " + join_names([str(i + 1) for i, _, _ in calls])
    else:
        step = "a step"
    domain = service.partition(".")[0]
    replacement = closest_action(service, services)
    said = (f"{step[:1].upper()}{step[1:]}"
            + (f", which would {doing}," if doing else "")
            + f" {'call' if len(calls) > 1 else 'calls'} {service}, which "
            "Home Assistant does not have.")
    if replacement:
        said += f" The closest action it has is {replacement}."
    elif any(str(x).lower().startswith(domain + ".") for x in services or ()):
        said += (f" None of the {spell_integration(domain)} actions it has "
                 "is close to it.")
    else:
        said += (f" It has no {spell_integration(domain)} actions at all, so "
                 "that integration is not set up, and no other action is "
                 "close to it.")
    return {"step": step, "said": said, "replacement": replacement}


def _top_step_calling(config: dict, missing: list[str]) -> str:
    """The path ("action/2") of the one top-level step that calls one of
    ``missing``, or "" when none or several do."""
    steps = config.get("actions", config.get("action"))
    steps = [steps] if isinstance(steps, dict) else steps
    if not isinstance(steps, list):
        return ""
    hits = [i for i, st in enumerate(steps) if isinstance(st, dict)
            and not _disabled(st)
            and str(st.get("action") or st.get("service") or "").strip()
            .lower() in missing]
    return f"action/{hits[0]}" if len(hits) == 1 else ""


def _dead_service_fix(words: list[dict]) -> str:
    """The step for missing actions: change each to the one replacement
    found, or say there is none to change it to, never a screen to look it
    up on (#1757)."""
    parts = []
    for w in words:
        if w["replacement"]:
            parts.append(f"Change {w['step']} to call {w['replacement']} "
                         "instead.")
        else:
            parts.append(f"Nothing Home Assistant has now is close to what "
                         f"{w['step']} calls: remove it, or ask brAIn in the "
                         "chat what it should do now.")
    return " ".join(parts)


def dead_service(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    services = set(snap.get("services") or [])
    if not services:
        return []
    out = []
    for kind, items in (("Automation", _automations(house)),
                        ("Script", _scripts(house))):
        for item in items:
            missing = sorted(s for s in
                             _service_calls(_enabled_only(item["config"]))
                             if s not in services)
            if not missing:
                continue
            if not house.should_report(item["entity_id"], "auto.dead_service"):
                continue
            words = [missing_action_words(house, item["config"], m, services)
                     for m in missing]
            hint = words[0]["replacement"] if len(missing) == 1 else ""
            said = {"kind": kind, "alias": item.get("alias") or "",
                    "key": (f"automation.{item['config'].get('id')}"
                            if kind == "Automation" else f"script.{item['id']}")}
            what = purpose(house, said)
            what = what[:1].upper() + what[1:]
            row = {
                "text": f"{_label(kind, item)} calls a service that no "
                        "longer exists",
                # What the household reads (#1670): what stops, in words.
                "headline": f"{what} uses an action Home Assistant no longer has",
                "detail": "Not registered: " + join_names(missing) + ". "
                          "The action fails every time it runs.",
                # Each missing action by name, the step that calls it and
                # the closest one Home Assistant has, or that none is close
                # (#1757). `detail` stays as it was: a changed detail wakes
                # a row the household answered "Don't remind me".
                "shown_detail": (" ".join(w["said"] for w in words)
                                 + " That step fails every time it runs, and "
                                 "anything after it in the same list does "
                                 "not happen."),
                "fix": _dead_service_fix(words),
                "severity": "serious",
                # Fixable only where brAIn knows the change: one missing
                # action with one action that stands in for it, or one
                # top-level step it can remove (#1686). Otherwise a person
                # picks the action.
                "fixable": bool(hint),
                "entity_id": item["entity_id"],
                "technical": [f"Not registered: {', '.join(missing)}"[:180]],
                "touches": touches(house, said),
            }
            path = (_top_step_calling(item["config"], missing)
                    if kind == "Automation" and not hint
                    and item["config"].get("id") is not None else "")
            if path:
                node = _walk_step(item["config"], path)
                doing = _doing(house, node) or "do its job"
                row["step_edit"] = {
                    "id": str(item["config"]["id"]), "path": path,
                    "do": "remove",
                    "service": str(node.get("action") or node.get("service")
                                   or "").strip().lower(),
                    "targets": _target_ids(node)[0]}
                row["fix_label"] = "Remove the step"
                row["fix"] = (f"Remove the step that would {doing}: Home "
                              "Assistant no longer has that action, so the "
                              "step fails every time. "
                              + (f"Or change it to call {hint} instead, the "
                                 "closest action Home Assistant has."
                                 if hint else
                                 "Nothing Home Assistant has now is close "
                                 "to it, so there is no action to change it "
                                 "to."))
                row["fixable"] = True
                row["shown_detail"] = (" ".join(w["said"] for w in words)
                                       + " It fails every time it runs, so "
                                       "the steps after it do not happen.")
            out.append(row)
    return out


# ---------------------------------------------------------------------------
# Trace-based checks: errors, conditions that never pass, triggers ignored
# while a run is still going
# ---------------------------------------------------------------------------

def _traced(house: House) -> list[dict]:
    """Every automation and script Core is running, keyed the way it traces.

    Read off the STATES rather than `automations.yaml`, for two reasons.
    Core keys a trace `automation.<config id>`, and the config id is on
    every automation's state as its `id` attribute — so a lookup by entity
    id, which is what this used to do, finds nothing for any automation
    whose id is not its slug, and the UI writes a millisecond timestamp.
    And an automation in a package or an `!include_dir_merge_list` split
    is a running automation with traces like any other, which a walk of
    one file cannot see. The YAML's alias is used where the file has the
    entry, because it is what the person typed; otherwise the state's own
    friendly name.

    A script's trace key is its `unique_id` — the key it has in
    `scripts.yaml` — read off the registry where the registry has it and
    off the object id otherwise, which is what it is at creation.
    """
    aliases = {}
    for cfg in house.snap.get("automations") or []:
        if isinstance(cfg, dict) and cfg.get("id") is not None:
            aliases[str(cfg["id"])] = str(cfg.get("alias") or "")
    out = []
    for eid, st in sorted(house.states.items()):
        attrs = st.get("attributes") or {}
        if eid.startswith("automation."):
            cid = attrs.get("id")
            if cid is None or str(cid) == "":
                continue  # no id, no trace anybody can find
            cid = str(cid)
            out.append({"key": f"automation.{cid}", "entity_id": eid,
                        "kind": "Automation",
                        "alias": aliases.get(cid) or str(
                            attrs.get("friendly_name") or eid)})
        elif eid.startswith("script."):
            reg = house.registry.get(eid) or {}
            uid = str(reg.get("unique_id") or eid.split(".", 1)[1])
            out.append({"key": f"script.{uid}", "entity_id": eid,
                        "kind": "Script",
                        "alias": str(attrs.get("friendly_name") or eid)})
    return out


def _short(row: dict) -> dict:
    """One run as Core's `short_dict`, whichever wrapper it arrived in.

    `trace/list` answers with the short dict itself. What Core STORES is
    `BaseTrace.as_dict()` — `{"extended_dict": {...}, "short_dict":
    {...}}` — and a row in that shape read at the top level has no
    `script_execution`, no `error` and no `timestamp`, which is how three
    checks were dead on every install while their tests passed on a
    flattened guess. A snapshot captured from either is read the same.
    """
    inner = row.get("short_dict")
    if isinstance(inner, dict):
        return inner
    inner = row.get("extended_dict")
    if isinstance(inner, dict):
        return inner
    return row


def _traces_for(snap: dict, key: str) -> list[dict]:
    """The runs Core holds for one `domain.item_id` key, oldest first.

    `not_triggered` rows are not runs (see `snapshot.live_traces`), and a
    run still `running` has no verdict yet; both are dropped here as well
    as at the fetch, so a snapshot captured by hand reads the same.
    """
    traces = snap.get("traces") or {}
    rows = traces.get(key)
    if isinstance(rows, dict):
        rows = list(rows.values())
    if not isinstance(rows, list):
        return []
    rows = [_short(r) for r in rows if isinstance(r, dict)]
    rows = [r for r in rows if not r.get("not_triggered")
            and r.get("state") != "running"]
    rows.sort(key=_trace_start_ts)
    return rows


def _runs_on_current_definition(snap: dict, key: str) -> list[dict]:
    """`_traces_for`, less the runs that started before the automation's
    definition last changed (#1939; `snapshot.definition_changes`).

    A run is a verdict on the steps it ran, and a step since rewritten is
    not the automation any more: "5 of 5 runs failed" about a call that was
    replaced days ago kept a repaired automation reported as failing until
    it happened to fire again. With every kept run older than the change
    the answer is empty — changed, not yet run again — and the checks that
    judge an automation by its runs file nothing, which lets an existing
    row clear. A key the journal never saw change keeps every run.
    """
    rows = _traces_for(snap, key)
    changed = (snap.get("definition_changed") or {}).get(key)
    if not changed:
        return rows
    return [r for r in rows if _trace_start_ts(r) >= float(changed)]


def _plain_data(value):
    """``value`` as JSON would carry it, so a definition read off the YAML
    compares with the one Core hands back over the WebSocket (a date, a
    tuple, a number key)."""
    try:
        return json.loads(json.dumps(value, default=str))
    except (TypeError, ValueError):
        return value


def _same_definition(ran, now) -> bool:
    """Whether the definition a run ran is the one the file holds now.

    A value the file holds as None is a tag `load_yaml_file` cannot read (a
    `!secret`, an `!include`, an `!input`), which Core resolved before the
    run: it matches anything, so a secret is never read as an edit."""
    if now is None:
        return True
    if isinstance(now, dict) and isinstance(ran, dict):
        return all(k in ran and _same_definition(ran[k], v)
                   for k, v in now.items()) and all(
            k in now for k in ran)
    if isinstance(now, list) and isinstance(ran, list):
        return len(now) == len(ran) and all(
            _same_definition(a, b) for a, b in zip(ran, now))
    return ran == now


def _steps_in(node):
    """Every mapping anywhere in a definition: each step, at any depth (a
    `choose` option's, a `sequence`'s, a `then`'s), and the rest."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _steps_in(value)
    elif isinstance(node, list):
        for value in node:
            yield from _steps_in(value)


def _step_changed_since(house: House, item: dict, last: dict) -> str:
    """Why the failed run is no verdict on the automation as it is now, or
    "" (#2040).

    The step the run stopped at is read out of the run's OWN definition
    (`snapshot.run_configs`, Core's `trace/get`) by its path, and looked for
    by its CONTENT in the file now: a step added or removed above it moves
    its path and changes nothing about it, so a failure that still happens
    is still reported. Changed means that step is nowhere in the definition
    now — rewritten or removed. Unknown — no run config, no file entry (a
    package), a blueprint (Core runs it expanded), a path the run's own
    definition does not hold — is "", and the run is judged as before.
    """
    got = (house.snap.get("run_configs") or {}).get(str(item.get("key") or ""))
    if not isinstance(got, dict) or str(got.get("run_id") or "") != str(
            last.get("run_id") or ""):
        return ""
    ran = got.get("config")
    cfg = _config_for(house, item)
    if not isinstance(ran, dict) or not isinstance(cfg, dict):
        return ""
    if cfg.get("use_blueprint") is not None or ran.get("use_blueprint"):
        return ""
    ran, cfg = _plain_data(ran), _plain_data(cfg)
    path = str(last.get("last_step") or "")
    old_step = _walk_step(ran, path) if path else None
    if not isinstance(old_step, dict):
        return ""
    if any(_same_definition(old_step, step) for step in _steps_in(cfg)):
        return ""
    return ("The step this run stopped at has been changed since, and it "
            "has not run again.")


def _trace_start(trace: dict) -> str:
    return str((trace.get("timestamp") or {}).get("start") or "")


def _trace_start_ts(trace: dict) -> float:
    """When a run started, as a TIME. Sorting the ISO strings orders two
    offsets wrongly and an unparseable stamp first, which is a run read
    as older than it is."""
    return parse_ts(_trace_start(trace)) or 0.0


def _trace_end_ts(trace: dict) -> float:
    """When a run finished (its start when Core recorded no finish)."""
    stamp = (trace.get("timestamp") or {}).get("finish")
    return parse_ts(stamp) or _trace_start_ts(trace)


def _errored(trace: dict) -> bool:
    """A run that failed. One that only found nobody in the game to aim at
    (`target_offline_error`) did what it should with nobody playing."""
    if target_offline_error(trace.get("error")):
        return False
    return (str(trace.get("script_execution") or "") == "error"
            or bool(trace.get("error")))


# A run's own `last_triggered` lands a moment after it starts and before it
# finishes; one later than the errored run's finish by more than this is a
# later run, whatever the trace window still holds.
LATER_RUN_SLACK_S = 1.0


def _label_of(item: dict) -> str:
    return f"{item['kind']} '{item['alias']}'"


def _plain_error(house: House, error) -> tuple[str, list[str]]:
    """A trace's error in the words a person reads, and the ids it named.

    Core writes the entity ids into the error ("Entity switch.pump_3 is
    unavailable"), and an id is a thing a person has to translate; each
    one the house has a domain for becomes its name (or the id read
    aloud), and the ids go in the row's evidence instead."""
    text = " ".join(house_words.without_links(error).split())
    ids: list[str] = []
    services = set(house.snap.get("services") or ())

    def name(m: re.Match) -> str:
        eid = f"{m.group(1)}.{m.group(2)}"
        if m.group(1) not in house.known_domains or eid in services:
            return m.group(0)
        if eid not in ids:
            ids.append(eid)
        return house.label(eid)

    return _ERROR_ID_RE.sub(name, text), ids


_ERROR_ID_RE = re.compile(r"(?<![\w.])([a-z_]+)\.([a-z0-9_]+)(?![\w])")

# A trace names the step it stopped at by its path in the config
# ("action/0/choose/1/sequence/0"), which is a key a person never sees.
# The step is found by walking that path and is named by what it does.
_PLURAL_KEY = {"action": "actions", "actions": "action",
               "trigger": "triggers", "triggers": "trigger",
               "condition": "conditions", "conditions": "condition"}
_SERVICE_VERBS = {"turn_on": "turn on", "turn_off": "turn off",
                  "toggle": "toggle", "open_cover": "open",
                  "close_cover": "close", "lock": "lock", "unlock": "unlock",
                  "set_temperature": "set the temperature of",
                  "set_hvac_mode": "set the mode of", "play_media": "play on",
                  "select_option": "set", "set_value": "set",
                  "press": "press", "reload": "reload",
                  "media_pause": "pause", "media_play": "play",
                  "media_stop": "stop"}


def _config_for(house: House, item: dict) -> dict | None:
    key = str(item.get("key") or "")
    domain, _, ident = key.partition(".")
    if domain == "automation":
        for cfg in house.snap.get("automations") or []:
            if isinstance(cfg, dict) and str(cfg.get("id")) == ident:
                return cfg
    elif domain == "script":
        cfg = (house.snap.get("scripts") or {}).get(ident)
        if isinstance(cfg, dict):
            return cfg
    return None


def _walk_step(cfg, path: str):
    """The node a trace's step path names, or None where the config does
    not hold it (edited since, or a path this cannot read)."""
    node = cfg
    for part in [p for p in str(path or "").split("/") if p]:
        if part.isdigit():
            i = int(part)
            if isinstance(node, list) and i < len(node):
                node = node[i]
            elif isinstance(node, dict) and i == 0:
                continue  # a single step written without its list
            else:
                return None
        elif isinstance(node, dict):
            if part in node:
                node = node[part]
            elif _PLURAL_KEY.get(part) in node:
                node = node[_PLURAL_KEY[part]]
            else:
                return None
        else:
            return None
    return node


_TEMPLATE_RE = re.compile(r"\{\{|\{%")
_LABEL_CALL_RE = re.compile(
    r"\b(label|area)_entities\(\s*['\"]([^'\"]+)['\"]\s*\)")


def _templated(value) -> bool:
    return isinstance(value, str) and bool(_TEMPLATE_RE.search(value))


def _target_ids(step: dict) -> tuple[list[str], list[str]]:
    """(the entity ids a step names, the templates it works them out
    with). A template is never an id: pasted as one it read "turn off the
    {{ states “light | rejectattr(…" on the card (#1330)."""
    ids: list[str] = []
    templates: list[str] = []
    for holder in (step.get("target"), step.get("data"), step):
        if isinstance(holder, dict):
            for e in listify(holder.get("entity_id")):
                if _templated(e):
                    templates.append(e)
                elif isinstance(e, str) and "." in e:
                    ids.append(e)
    return list(dict.fromkeys(ids)), templates


def _template_words(domain: str, templates: list[str]) -> str:
    """What a templated target picks, said plainly: "every light not
    labelled always on", "every light in the kitchen", or "every light it
    picks when it runs" when the template filters by something else."""
    noun = domain.replace("_", " ")
    for tpl in templates:
        m = _LABEL_CALL_RE.search(tpl)
        if not m:
            continue
        what = m.group(2).replace("_", " ")
        negated = bool(re.search(r"\breject(?:attr)?\b|\bnot in\b",
                                 tpl[:m.start()]))
        if m.group(1) == "label":
            return (f"every {noun} {'not ' if negated else ''}labelled "
                    f"{what}")
        return f"every {noun} {'outside' if negated else 'in'} the {what}"
    return f"every {noun} it picks when it runs"


def _doing(house: House, node) -> str:
    """What a service step does ("turn on Kitchen"), or "" when the step
    is not a call this can say."""
    if not isinstance(node, dict):
        return ""
    service = str(node.get("action") or node.get("service") or "")
    if "." not in service:
        return ""
    domain, _, verb = service.partition(".")
    ids, templates = _target_ids(node)
    names = [house.label(e) for e in ids]
    if notify_kinds.acts_in(service) == "notify":
        return "send a notification"
    if domain in ("script", "scene") and not names and not templates:
        return f"run the {domain} “{verb.replace('_', ' ')}”"
    words = _SERVICE_VERBS.get(verb, verb.replace("_", " "))
    if templates:
        names.append(_template_words(domain, templates))
    if names:
        return f"{words} {join_names(names, limit=3)}"
    return f"{words} ({domain.replace('_', ' ')})"


def step_words(house: House, item: dict, path: str) -> str:
    """The step a run stopped at, as what it does ("when it tried to turn
    on Kitchen"), or "" when the step cannot be found or said."""
    node = _walk_step(_config_for(house, item), path)
    if not isinstance(node, dict):
        return ""
    doing = _doing(house, node)
    if doing:
        return f"when it tried to {doing}"
    if "delay" in node or "wait_template" in node or "wait_for_trigger" in node:
        return "while it was waiting"
    if "choose" in node or "if" in node:
        return "while it was choosing what to do"
    if "condition" in node:
        return "while it was checking a condition"
    if "scene" in node:
        return "when it tried to set a scene"
    if "event" in node:
        return "when it tried to fire an event"
    return ""


def _step_candidates(house: House, node: dict) -> list[str]:
    """The entities a call step could have acted on: the ids it names, and
    for a templated target every entity of the call's domain."""
    ids, templates = _target_ids(node)
    service = str(node.get("action") or node.get("service") or "")
    domain = service.partition(".")[0] if "." in service else ""
    if templates and domain:
        ids += [e for e in sorted(house.states) if e.startswith(domain + ".")
                and e not in ids]
    return ids


def _who_failed(house: House, node, error: str) -> str:
    """The one entity of a failed step its error is about, or "".

    Read off the error's own words, against the step's own targets only:
    an entity id it writes out, an address that entity answers on, or its
    name or its device's name. Two or none is "" (never a guess)."""
    if not isinstance(node, dict):
        return ""
    text = str(error or "")
    low = " " + text.lower() + " "
    hits = []
    for eid in _step_candidates(house, node):
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        names = {house.name(eid)}
        dev = house.device_of(eid)
        if dev:
            names.add(house.device_name(dev))
        addresses = {str(attrs.get(k) or "") for k in
                     ("ip", "ip_address", "host")} - {""}
        if (re.search(r"(?<![\w.])" + re.escape(eid) + r"(?![\w])", text)
                or any(re.search(r"(?<![\d.])" + re.escape(a) + r"(?![\d])",
                                 text) for a in addresses)
                or any(len(n) >= 4 and re.search(
                    r"(?<![\w])" + re.escape(n.lower()) + r"(?![\w])", low)
                    for n in names if n)):
            hits.append(eid)
    return hits[0] if len(hits) == 1 else ""


def _steps_after(cfg, path: str) -> list:
    """The steps a run stopped at ``path`` never reached in the same list
    (none when the step carries `continue_on_error`)."""
    parts = [p for p in str(path or "").split("/") if p]
    if not parts or not parts[-1].isdigit():
        return []
    parent = _walk_step(cfg, "/".join(parts[:-1]))
    i = int(parts[-1])
    if not isinstance(parent, list) or i >= len(parent):
        return []
    node = parent[i]
    if isinstance(node, dict) and node.get("continue_on_error"):
        return []
    return parent[i + 1:]


def stopped_words(house: House, item: dict, path: str, error: str) -> dict:
    """What the failed step's error says about who stopped the run and what
    the run left undone (#1330): ``{who, entity, said}``, empty when the
    error names none of the step's targets."""
    cfg = _config_for(house, item)
    node = _walk_step(cfg, path)
    eid = _who_failed(house, node, error)
    if not eid:
        return {}
    name = house.label(eid)
    ids, templates = _target_ids(node)
    said = f"The error came from {name}."
    if templates or len(ids) > 1:
        # Core sends a call to every target of a step together and raises
        # the first error once they have all answered; which ones a
        # template picked is not in the trace, so they are not counted.
        said += (" The step's other targets were still sent it, but the "
                 "run stopped there")
    else:
        said += " The run stopped there"
    later = _steps_after(cfg, path)
    after = [d for d in (_doing(house, n) for n in later) if d]
    if later and len(after) == len(later) and len(after) <= 3:
        said += (", so these did not happen: " + "; ".join(after) + ".")
    elif later:
        said += (f", so the {len(later)} step{'s' if len(later) > 1 else ''}"
                 " after it did not run.")
    else:
        said += "."
    return {"who": name, "entity": eid, "said": said}


def _error_key(error) -> str:
    """Two errors are one root cause when they say the same thing: case,
    spacing and the numbers in them folded."""
    return re.sub(r"\d+", "#", " ".join(str(error or "").lower().split()))


_NO_ANSWER = ("unavailable", "unknown")


def _failed_on_settled(house: House, item: dict, last: dict) -> bool:
    """True, with its trail line, when the step a run failed at calls a
    device the household said is finished with (not in use, retired, broken:
    `House.settled_device`, the one reader every check shares). Its failing
    is expected, and a card about it is a card about a decision somebody
    already made (1582)."""
    path = last.get("last_step")
    node = _walk_step(_config_for(house, item), path)
    if not isinstance(node, dict):
        return False
    targets = list(dict.fromkeys(_step_candidates(house, node)))
    if not targets:
        return False
    # Every target of the step must be settled: a step that also calls a
    # device that is in use is still a step worth reporting.
    for eid in targets:
        if not house.settled_device(house.device_of(eid), eid,
                                    "auto.trace_error"):
            return False
    house.gave_up("auto.trace_error", [{"entity_id": item["entity_id"]}],
                  f"it failed calling {join_names([house.label(e) for e in targets], limit=3)},"
                  " which you said is not in use", kind="explained")
    return True


def trace_cause(house: House, item: dict, last: dict) -> str:
    """What a failed run failed AT, as the key a Wrong on its row is kept
    under (`cause`, #1664): the automation and the entities its failed step
    called, else the automation and its error folded (`_error_key`). An
    owner who says the lamp is unpowered on purpose has answered this
    automation failing at that lamp — not the same automation failing at
    another device, or with another error where no device is named."""
    eid = str(item.get("entity_id") or "")
    node = _walk_step(_config_for(house, item), last.get("last_step"))
    targets = (sorted(set(_step_candidates(house, node)))
               if isinstance(node, dict) else [])
    if targets:
        return f"{eid}|" + ",".join(targets)
    return f"{eid}|error:{_error_key(last.get('error'))}"


def _explained_by_owner(house: House, item: dict, last: dict) -> bool:
    """True, with its trail line, when the household already explained
    this automation failing at the devices its failed step could not reach
    (an overnight card answered "it only switches the light, the lamp
    stays powered"): the overnight check's identity for that error,
    `sre.reach_key`'s "<automation>|did not reach <devices>", read off the
    snapshot (`explained_errors`). Only while a target is down, as there:
    the same automation failing at a device that answers is news (1582)."""
    explained = set(house.snap.get("explained_errors") or ())
    eid = str(item.get("entity_id") or "")
    kind, _, obj = eid.partition(".")
    if not explained or kind not in ("automation", "script") or not obj:
        return False
    node = _walk_step(_config_for(house, item), last.get("last_step"))
    if not isinstance(node, dict):
        return False
    down = set()
    for target in _step_candidates(house, node):
        st = house.states.get(target)
        if isinstance(st, dict) and str(st.get("state") or "") in (
                "unavailable", "unknown", ""):
            dev = house.device_of(target)
            down.add(str((dev or {}).get("id") or target))
    if not down or f"{kind}:{obj}|did not reach {','.join(sorted(down))}" \
            not in explained:
        return False
    house.gave_up("auto.trace_error", [{"entity_id": eid}],
                  "you explained this on the overnight check's card",
                  kind="explained")
    return True


# The checks whose answer is about a device being unavailable: a reason
# given on one of them ("the bulb is unpowered on purpose, its plug stays on
# so the mesh keeps routing") explains a run that failed at that device.
DOWN_EXPLAINED_BY = frozenset({"auto.trace_error", "dev.unavailable",
                               "dev.zha_unseen", "net.connectivity",
                               "net.silent", "net.zigbee_silent"})


def _down_targets(house: House, item: dict, last: dict,
                  stopped: dict) -> list[str]:
    """The targets the failed step named that were unavailable when the
    run ended and still are (#1754): the live state is unavailable or
    unknown and has been since before the run. Read from structure only,
    never from the error's words. The one target the error names
    (`stopped_words`) must be one of them; with none named, any named
    target down counts. A templated target is never read, and a media
    player is `player_words`' to say."""
    node = _walk_step(_config_for(house, item), last.get("last_step"))
    if not isinstance(node, dict):
        return []
    end = _trace_end_ts(last)
    down = []
    for eid in _target_ids(node)[0]:
        st = house.states.get(eid)
        if not isinstance(st, dict) or domain_of(eid) == "media_player":
            continue
        if str(st.get("state") or "") not in _NO_ANSWER:
            continue
        since = parse_ts(st.get("last_changed"))
        if since is None or since > end + LATER_RUN_SLACK_S:
            continue
        down.append(eid)
    named = (stopped or {}).get("entity")
    if named and named not in down:
        return []
    return [named] if named else down


def _zigbee_router(house: House, eid: str) -> bool:
    """Whether the registries say this entity's device is a plugged-in
    Zigbee device other Zigbee devices route through: ZHA's own
    `power_source`/`device_type` for the device (`network._zha_mains`).
    False wherever ZHA was not read or does not list it."""
    from .network import _zha_mains  # noqa: PLC0415 — the one reader
    dev = house.device_of(eid)
    dev_id = str((dev or {}).get("id") or "")
    if not dev_id:
        return False
    for zha in house.snap.get("zha_devices") or ():
        if (isinstance(zha, dict) and str(zha.get("device_reg_id") or "")
                == dev_id):
            return _zha_mains(zha)
    return False


def _down_explained(house: House, item: dict, down: list[str],
                    now: float) -> bool:
    """True, with its trail line, when the household explained every
    unavailable target: a correction rule or a Wrong with a reason under
    one of the unavailability checks (`DOWN_EXPLAINED_BY`) on it or its
    device (`House.owner_explained`, which never covers a lock, an alarm,
    a smoke, leak or gas device or a protected entity). A deliberate
    set-up, said once, is not asked about again as a failing automation."""
    said = []
    for eid in down:
        why = house.owner_explained(eid, DOWN_EXPLAINED_BY, now)
        if not why:
            return False
        said.append(house.label(eid))
    house.gave_up("auto.trace_error", [{"entity_id": item["entity_id"]}],
                  f"it failed at {join_names(said, limit=3)}, which was "
                  "unavailable, and you explained why it is",
                  kind="explained")
    return True


def _down_words(house: House, item: dict, down: list[str], step: str,
                tally: str) -> dict:
    """The row's words when the step failed because what it called was
    not answering (#1754): a question about the device and its network,
    not "the automation is failing"."""
    names = join_names([house.label(e) for e in down], limit=3)
    plural = len(down) > 1
    since = [parse_ts((house.states.get(e) or {}).get("last_changed"))
             for e in down]
    since = [t for t in since if t is not None]
    routers = [e for e in down if _zigbee_router(house, e)]
    said = (f"It stopped {step}" if step else "It stopped partway") + (
        f": {names} {'were' if plural else 'was'} unavailable"
        + (f" (since {when(min(since))})" if since else "")
        + ", so Home Assistant could not send the step. The automation's "
        "own steps are not the problem.")
    if routers:
        said += (f" {join_names([house.label(e) for e in routers], limit=3)} "
                 f"{'are plugged-in Zigbee devices' if len(routers) > 1 else 'is a plugged-in Zigbee device'}"
                 " that other Zigbee devices can route through, so "
                 "while it is unavailable the devices around it may be "
                 "harder to reach too.")
    return {
        "headline": (f"{names} {'were' if plural else 'was'} not answering "
                     f"when {purpose(house, item)} ran"),
        "shown_detail": said + tally,
        "fix": (f"Is {names} meant to be without power or off the network "
                "at times? If so, dismiss this and say so: brAIn then "
                f"leaves {purpose(house, item)} failing at "
                f"{'them' if plural else 'it'} alone. If not, check "
                f"{'their' if plural else 'its'} power and "
                f"{'their' if plural else 'its'} connection; the "
                "automation works again by itself once "
                f"{'they answer' if plural else 'it answers'}."),
    }


def _failed_player(house: House, item: dict, path: str, stopped: dict) -> dict:
    """``stopped``, or the one media player the failed step targets when the
    error names nobody ("command to the player failed")."""
    if (stopped or {}).get("entity"):
        return stopped
    node = _walk_step(_config_for(house, item), path)
    players = [e for e in _step_candidates(house, node)
               if domain_of(e) == "media_player"] if isinstance(node, dict) else []
    if len(set(players)) != 1:
        return {}
    return {"who": house.label(players[0]), "entity": players[0]}


def player_words(house: House, stopped: dict) -> dict:
    """What the house knows of the media player a failed step called:
    ``{"state", "said", "offline"}``, or {} when the step's failing target is
    not a media player. The call it could not make is the player's, so the
    card says which player, whether it answers now and since when (1533)."""
    eid = str((stopped or {}).get("entity") or "")
    if not eid or domain_of(eid) != "media_player":
        return {}
    st = house.states.get(eid) or {}
    state = str(st.get("state") or "")
    since = when(parse_ts(st.get("last_changed"))) if parse_ts(
        st.get("last_changed")) else ""
    if state in _NO_ANSWER or not state:
        # An unavailable state began when it last answered.
        said = (f"{stopped['who']} is not answering now"
                + (f" and has been unavailable since {since}" if since else "") + ".")
        return {"state": state, "said": said, "offline": True,
                "who": stopped["who"]}
    return {"state": state,
            "said": f"{stopped['who']} answers now ({state}).",
            "offline": False, "who": stopped["who"]}


def purpose(house: House, item: dict) -> str:
    """What an automation is FOR, as a card's title names it (#1640): "the
    Front door automation" from the one thing its triggers watch, else its
    alias when that is a name rather than a sentence ("the “Warm the car”
    automation"), else "an automation". Never the whole alias: a sentence-
    long one ran a title to seven lines on a phone."""
    kind = str(item.get("kind") or "Automation").lower()
    cfg = _config_for(house, item) or {}
    watched: list[str] = []
    for trig in _triggers(cfg):
        watched += [e for e in _watched(house, trig) if e not in watched]
    names = list(dict.fromkeys(house.label(e) for e in watched if e))
    if len(names) == 1:
        return f"the {names[0]} {kind}"
    alias = " ".join(str(item.get("alias") or "").split())
    named = finding_words.alias_name(alias)
    if named != alias:
        # No alias, only an id in its place (#1739): the name Home
        # Assistant shows for it, else the words of the id.
        eid = str(item.get("entity_id") or "")
        shown = house.name(eid) if eid else ""
        if shown and shown != eid and finding_words.alias_name(shown) == shown:
            named = shown
    if named and len(named) <= finding_words.ALIAS_NAME_MAX:
        return f"the “{named}” {kind}"
    return f"an {kind}" if kind == "automation" else f"a {kind}"


def touches(house: House, item: dict, node=None) -> list[str]:
    """The entities an automation watches and the failed step acts on: what
    its row's consequence class is read from (`importance`), never shown."""
    cfg = _config_for(house, item) or {}
    out: list[str] = []
    for trig in _triggers(cfg):
        out += _watched(house, trig)
    if isinstance(node, dict):
        out += _target_ids(node)[0]
    return [e for e in dict.fromkeys(out) if "." in e][:12]


def _platform(house: House, eid: str) -> str:
    return str((house.registry.get(eid) or {}).get("platform") or "")


def _registry_maps(house: House) -> dict:
    """The registries as `step_edit.strangers` reads them, once a House."""
    maps = getattr(house, "_step_maps", None)
    if maps is None:
        maps = step_edit.registry_maps(house.entities, house.devices.values())
        house._step_maps = maps
    return maps


def _error_targets(house: House, node, error: str) -> dict:
    """The targets a failed step's error names that the registries say the
    step's integration cannot act on (#1832): ``{"service", "integration",
    "foreign", "gone", "devices", "targets", "all"}``, or {}.

    Read from structure: the step's own targets against the entity and
    device registries (`step_edit.strangers`, one rule for the trace and a
    drafted automation), and the entity ids Core wrote into the error,
    each looked up — ``foreign`` is one the registry files under another
    integration, ``gone`` one Home Assistant has no record of (no state and
    no registry row) or, for an integration's own action, one that has a
    state and no registry row (no integration owns it). The error's words
    are never read for what they say, only for the ids in them."""
    if not isinstance(node, dict):
        return {}
    service = str(node.get("action") or node.get("service") or "").strip().lower()
    integration = service.partition(".")[0]
    if "." not in service or "{" in service \
            or integration in step_edit.ANY_ENTITY_DOMAINS:
        return {}
    maps = _registry_maps(house)
    found = step_edit.strangers(node, maps)
    foreign = list(found.get("entities") or [])
    devices = list(found.get("devices") or [])
    ids, _templates = _target_ids(node)
    services = set(house.snap.get("services") or ())
    named = [f"{m.group(1)}.{m.group(2)}" for m in _ERROR_ID_RE.finditer(
        house_words.without_links(str(error or "")))]
    owners = set((maps.get("platform") or {}).values()) | {
        d for doms in (maps.get("device_integrations") or {}).values()
        for d in doms} | step_edit.HUB_DOMAINS
    gone: list[str] = []
    for eid in dict.fromkeys(named):
        if eid in services or eid in foreign or eid in gone:
            continue
        if eid not in ids and domain_of(eid) not in house.known_domains:
            continue
        if eid in house.registry:
            # Filed under another integration: the trace's own test, asked
            # of an entity the step reached through a device or an area.
            if step_edit.strangers({"action": service,
                                    "target": {"entity_id": eid}}, maps):
                foreign.append(eid)
            continue
        if eid not in house.states:
            gone.append(eid)
        elif integration in owners and domain_of(eid) != integration:
            # A state and no registry row: no integration's config entry
            # holds it, so the integration's own action cannot reach it.
            gone.append(eid)
    if not foreign and not gone and not devices:
        return {}
    bad = set(foreign) | set(gone)
    return {"service": service, "integration": integration,
            "foreign": foreign, "gone": gone, "devices": devices,
            "targets": ids,
            "all": (bool(ids) and set(ids) <= bad
                    and len(devices) == len(_ids_of(node, "device_id")))}


def _ids_of(node: dict, key: str) -> list[str]:
    out: list[str] = []
    for holder in (node.get("target"), node.get("data"), node):
        if isinstance(holder, dict):
            out += [str(x) for x in listify(holder.get(key))
                    if isinstance(x, str)]
    return list(dict.fromkeys(out))


def _stand_in(house: House, eid: str, integration: str,
              own_domain: bool) -> tuple[str, str]:
    """(the one entity a failed step could call instead of ``eid``, why),
    or ("", "") (#1832). The same domain as ``eid``, one the action can
    reach (the action's integration's own, or any for an action of the
    entity's own domain), and in this order: the only such entity on
    ``eid``'s device, the only one in its room, or — for an entity Home
    Assistant no longer has — the one `dashboards.replacement` reads off
    structure. Never a guess between two."""
    from .dashboards import replacement  # noqa: PLC0415 — sibling check

    domain = domain_of(eid)

    def reachable(cand: str) -> bool:
        if cand == eid or domain_of(cand) != domain:
            return False
        if cand not in house.states:
            return False
        reg = house.registry.get(cand) or {}
        if reg.get("disabled_by"):
            return False
        return own_domain or str(reg.get("platform") or "") == integration

    pool = [e for e in house.registry if reachable(e)]
    noun = _DOMAIN_NOUN.get(domain, domain.replace("_", " "))
    hub = "" if own_domain else spell_integration(integration) + " "
    device = house.device_of(eid)
    if device:
        mine = [e for e in pool
                if (house.registry.get(e) or {}).get("device_id")
                == device.get("id")]
        if len(mine) == 1:
            return mine[0], (f"the only {hub}{noun} on "
                             f"{house.device_name(device)}")
    area = house.area_id_of(eid)
    if area:
        here = [e for e in pool if house.area_id_of(e) == area]
        if len(here) == 1:
            return here[0], (f"the only {hub}{noun} in the "
                             f"{house.areas.get(area) or area}")
    if eid not in house.states and eid not in house.registry:
        cand, why = replacement(house, eid)
        if cand and reachable(cand):
            return cand, why
    return "", ""


def _error_target_change(house: House, item: dict, path: str,
                         node: dict, found: dict) -> dict:
    """The change a step whose targets its action cannot reach offers
    (#1832): take them out of the step (`drop`, the step goes when none is
    left), or switch the step off when they are reached through a device
    or nothing else would be left (`disable`); and, beside it, the one
    entity that could stand in for each, with what it was chosen by."""
    ident = str(item.get("key") or "").partition(".")[2]
    service, integration = found["service"], found["integration"]
    hub = spell_integration(integration)
    own_domain = all(domain_of(e) == integration
                     for e in found["foreign"] + found["gone"])
    bad = found["foreign"] + found["gone"]
    in_step = [e for e in bad if e in found["targets"]]
    cfg = _config_for(house, item) or {}
    doing = _doing(house, node) or "do its job"
    names = join_names([house.label(e) for e in bad]
                       + [house.device_name(house.devices[d])
                          for d in found["devices"] if d in house.devices],
                       limit=3)
    why = []
    for e in found["foreign"]:
        plat = _platform(house, e)
        why.append(f"{house.label(e)} is "
                   + (f"connected through {spell_integration(plat)}, not "
                      f"{hub}" if plat else f"not a {hub} device"))
    for e in found["gone"]:
        why.append(f"Home Assistant no longer has {house.label(e)}"
                   if e not in house.states else
                   f"{house.label(e)} belongs to no integration in Home "
                   f"Assistant's registry, {hub} included")
    for d in found["devices"]:
        if d in house.devices:
            why.append(f"{house.device_name(house.devices[d])} is not a "
                       f"{hub} device")
    base = {"id": ident, "path": path, "service": service,
            "targets": found["targets"]}
    nested = path.count("/") > 1
    if (in_step and len(in_step) == len(bad) and not found["devices"]
            and (not found["all"] or (not nested
                                      and step_edit.top_level_steps(cfg) > 1))):
        short = house.label(in_step[0]) if len(in_step) == 1 else ""
        edit = {**base, "do": "drop", "drop": in_step}
        if found["gone"]:
            edit["gone"] = [e for e in found["gone"] if e in in_step]
        label = (f"Take out {short}" if short and len(short) <= 24
                 else "Fix the step")
        edit_said = (f"Take {names} out of the step that would {doing}"
                     + (": nothing else is left in it, so the step goes and "
                        "the rest of the automation runs as before."
                        if found["all"] else
                        "; the step still does the rest."))
    else:
        edit = {**base, "do": "disable"}
        if found["gone"]:
            edit["gone"] = list(found["gone"])
        label = "Switch the step off"
        edit_said = (f"Switch off the step that would {doing}. It stays in "
                     "the automation, switched off, so you can still see "
                     "what it was for.")
    stand_ins = []
    evidence = []
    for e in bad:
        cand, chosen = _stand_in(house, e, integration, own_domain)
        if cand:
            stand_ins.append(f"{house.label(cand)} for {house.label(e)} "
                             f"({chosen})")
            evidence += evidence_for([cand], f"could stand in for "
                                     f"{house.label(e)}: {chosen}")
    said = "; ".join(why)
    said = (said[:1].upper() + said[1:] + ", so that step fails every "
            "time. " + edit_said)
    if stand_ins:
        said += (" Or point the step at " + join_names(stand_ins, limit=3)
                 + " instead.")
    else:
        said += (" brAIn found nothing of the same kind "
                 + (f"on {hub} " if not own_domain else "")
                 + "next to it to point the step at instead.")
    return {"edit": edit, "who": names, "label": label, "said": said,
            "evidence": evidence}


def _step_change(house: House, item: dict, path: str, stopped: dict,
                 later: list, error: str = "") -> dict:
    """The one change a failed step's card can offer as an edit, or {}:
    ``{"edit", "said", "label", "who"}``. Only for an automation in
    automations.yaml (the writer edits that file), and only a change the
    trace and the registry show: the step's action is gone (remove it), its
    integration was sent something it does not control (take that out), or
    a named device did not answer and steps after it were skipped (let the
    rest run past it)."""
    key = str(item.get("key") or "")
    domain, _, ident = key.partition(".")
    if domain != "automation" or not ident:
        return {}
    node = _walk_step(_config_for(house, item), path)
    if not isinstance(node, dict):
        return {}
    services = set(house.snap.get("services") or ())
    service = str(node.get("action") or node.get("service") or "").strip().lower()
    doing = _doing(house, node) or "do its job"
    if services and "." in service and "{" not in service \
            and service not in services:
        edit = {"id": ident, "path": path, "do": "remove",
                "service": service, "targets": _target_ids(node)[0]}
        # The action by name, and the one Home Assistant has that stands in
        # for it, or that none does (#1757).
        words = missing_action_words(house, _config_for(house, item) or {},
                                     service, services)
        return {"edit": edit, "label": "Remove the step",
                "said": (words["said"] + f" Remove the step that would "
                         f"{doing}, because it fails every time and the rest "
                         "never runs"
                         + (f", or change it to call {words['replacement']}."
                            if words["replacement"] else "."))}
    # A target its action cannot reach — another integration's, or one Home
    # Assistant has no record of — named off the registries and the ids in
    # the error, with what could stand in for it (#1832).
    found = _error_targets(house, node, error)
    if found:
        return _error_target_change(house, item, path, node, found)
    if stopped and later:
        edit = {"id": ident, "path": path, "do": "carry_on",
                "service": service, "targets": _target_ids(node)[0]}
        return {"edit": edit, "label": "Let the rest run",
                "said": (f"Let the steps after it run even when "
                         f"{stopped['who']} does not answer, so the rest of "
                         "the automation still happens. Or bring "
                         f"{stopped['who']} back so it answers.")}
    return {}


# What a card says when brAIn knows no change that would stop the error:
# the choice is the household's, and the card says which choices there are.
NO_KNOWN_CHANGE = ("brAIn cannot tell from the error which change would stop "
                   "it. Ask brAIn to rewrite the failing step, turn the "
                   "automation off in Home Assistant, or dismiss this if it "
                   "does what you want.")


def _trace_fix(item: dict, stopped: dict, failed: int, runs: int,
               player: dict | None = None) -> str:
    """The step a failed run's card proposes when no edit is offered, or
    why there is none: never empty, and never a promise of a change brAIn
    has not worked out (#1683)."""
    if player:
        who = player["who"]
        if player["offline"]:
            return (f"Switch {who} on and check it is on the network: "
                    "the automation works again by itself once it answers.")
        if failed == 1 and runs > 1:
            return (f"Nothing to change: {who} answers now and the call "
                    "failed once. brAIn says so again if it keeps failing; "
                    "dismiss this if you don't need to hear about it.")
        return (f"{who} answers now, so it refused the call while it "
                "looked fine from here. Restart it; if the calls keep "
                "failing after that, the fault is in the player itself "
                "and nothing in this house can change it.")
    if failed == 1 and runs > 1:
        other = ("its other run" if runs == 2
                 else f"its other {runs - 1} runs")
        return (f"Nothing to change yet, because {other} went through: "
                + (f"{stopped['who']} not answering once"
                   if stopped else "one thing not answering once")
                + " is the likelier cause, and brAIn says so again if it "
                "keeps failing. Dismiss this if you don't need to hear "
                "about it.")
    if stopped:
        return (f"Bring {stopped['who']} back so it answers: the automation "
                "works again by itself once it does.")
    return NO_KNOWN_CHANGE


# A brAIn automation (one that calls brAIn's own actions) fails while the
# account's usage limit refuses brAIn's runs: that is the limit, already
# shown as a fault, and not a second problem with a different fix (#1669).
# A run is the limit's when a refusal was journaled within this long of it.
LIMIT_SLACK_S = 15 * 60
LIMIT_REASON = ("it failed while the account's usage limit was refusing "
                "brAIn's runs; it is raised only if it still fails after the "
                "limit lifts")


# The actions that reach brAIn through Home Assistant's own services rather
# than brAIn's (#2237): an AI Task aimed at brAIn's AI Task entity, and a
# conversation aimed at brAIn's agent. Which one is brAIn's is read off the
# registry (the entity's platform) and the config entries (an agent named
# by its entry id), never off a name.
BRAIN_DOMAIN = "brain"
_VIA_SERVICES = frozenset({"ai_task.generate_data", "ai_task.generate_image",
                           "conversation.process"})


def brain_targets(entities=(), config_entries=()) -> frozenset[str]:
    """The entity ids and config entry ids that are brAIn's own: what an
    `ai_task.*` step's entity or a `conversation.process` step's
    ``agent_id`` names when it asks brAIn."""
    out = {str(e.get("entity_id")) for e in entities or ()
           if isinstance(e, dict) and e.get("platform") == BRAIN_DOMAIN
           and e.get("entity_id")}
    out |= {str(e.get("entry_id")) for e in config_entries or ()
            if isinstance(e, dict) and e.get("domain") == BRAIN_DOMAIN
            and e.get("entry_id")}
    return frozenset(out)


def is_brain_step(node, targets=frozenset()) -> bool:
    """Whether one step asks brAIn: one of brAIn's own actions, or an AI
    Task or conversation whose entity or agent is brAIn's (``targets``,
    `brain_targets`). A step aimed at another agent is not."""
    if not isinstance(node, dict):
        return False
    service = str(node.get("action") or node.get("service") or "") \
        .strip().lower()
    if notify_kinds.acts_in(service) == BRAIN_DOMAIN:
        return True
    if service not in _VIA_SERVICES or not targets:
        return False
    named = set(_target_ids(node)[0])
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    agent = data.get("agent_id") or node.get("agent_id")
    if isinstance(agent, str):
        named.add(agent.strip())
    return bool(named & set(targets))


def calls_brain(config, targets=frozenset()) -> bool:
    """Whether an automation or script calls brAIn (`is_brain_step`)."""
    return any(is_brain_step(node, targets) for node in walk(config))


def _failed_on_limit(house: House, item: dict, last: dict) -> bool:
    """True, with its trail line, when ``last`` is a run that failed at one
    of brAIn's own actions while the usage limit refused brAIn's runs."""
    refusals = [float(t) for t in house.snap.get("limit_refusals") or ()
                if isinstance(t, (int, float))]
    if not refusals:
        return False
    # Only a failure AT a brAIn action: a brAIn automation whose other step
    # failed (a light, a lock) is that failure, and it is filed.
    node = _walk_step(_config_for(house, item), last.get("last_step"))
    if not is_brain_step(node, brain_targets(
            house.entities, house.snap.get("config_entries") or ())):
        return False
    # The run failed beside a refusal (brAIn's action was refused as it
    # ran); one that failed after the window reset has none near it.
    start, end = _trace_start_ts(last), _trace_end_ts(last)
    if not any(start - LIMIT_SLACK_S <= t <= end + LIMIT_SLACK_S
               for t in refusals):
        return False
    house.gave_up("auto.trace_error", [{"entity_id": item["entity_id"]}],
                  LIMIT_REASON, kind="explained")
    return True


def trace_error(snap: dict, now: float) -> list[dict]:
    """An automation or script whose most recent FINISHED run failed.

    "The last time it ran" has to be true when the card says it: runs are
    ordered by when they finished, compared as times, and a run the trace
    window does not hold still moved the automation's `last_triggered` — so
    an error followed by a run whose actions went ahead is history, and the
    row stops being reported (which is what lets `clear_resolved` take it
    away). One failure among clean runs is a blip worth a line, not a
    serious card; it is `serious` only when it keeps happening.

    Several automations ending in the SAME error are one root cause — a
    hub down, a service removed — and are one row naming every one of
    them, with `items` per automation so a Wrong answers each; two
    different errors are two rows.
    """
    house = House(snap)
    failing: list[dict] = []
    for item in _traced(house):
        rows = _runs_on_current_definition(snap, item["key"])
        if not rows:
            continue
        rows = sorted(rows, key=_trace_end_ts)
        last = rows[-1]
        if not _errored(last):
            continue
        attrs = (house.states.get(item["entity_id"]) or {}).get("attributes") or {}
        later = parse_ts(attrs.get("last_triggered"))
        if later is not None and later > _trace_end_ts(last) + LATER_RUN_SLACK_S:
            continue
        # A run on a step rewritten since is no verdict on the step there
        # now (#2040): nothing is filed, so the open row clears, and the
        # trail says it was fixed and has not run since.
        changed = _step_changed_since(house, item, last)
        if changed:
            house.gave_up("auto.trace_error", [{"entity_id": item["entity_id"]}],
                          changed, kind="explained")
            continue
        cause = trace_cause(house, item, last)
        if not house.should_report(item["entity_id"], "auto.trace_error",
                                   cause):
            continue
        if _failed_on_settled(house, item, last):
            continue
        if _explained_by_owner(house, item, last):
            continue
        if _failed_on_limit(house, item, last):
            continue
        down = _down_targets(house, item, last, stopped_words(
            house, item, last.get("last_step"), str(last.get("error") or "")))
        if down and _down_explained(house, item, down, now):
            continue
        failing.append({"item": item, "rows": rows, "last": last,
                        "failed": sum(1 for r in rows if _errored(r)),
                        "cause": cause, "down": down})

    groups: dict[str, list[dict]] = {}
    for f in failing:
        key = _error_key(f["last"].get("error"))
        # A run that failed at a device that was not answering is a
        # question about that device, asked on its own row (#1754).
        if f["down"]:
            key = ""
        groups.setdefault(key or f"\0{f['item']['entity_id']}", []).append(f)

    out = []
    for key, members in groups.items():
        if len(members) > 1 and key and not key.startswith("\0"):
            members = sorted(members, key=lambda f: f["item"]["entity_id"])
            error, ids = _plain_error(house, members[0]["last"].get("error"))
            short = error[:80].rsplit(" ", 1)[0] if len(error) > 80 else error
            names = join_names([f["item"]["alias"] for f in members], limit=6)
            entity_ids = [f["item"]["entity_id"] for f in members]
            out.append({
                "text": "Several automations fail with the same error: "
                        f"“{short.rstrip('.')}”",
                "detail": (f"{len(members)} ended in the same error the last "
                           f"time they ran: {names}. The error: "
                           f"{error[:300].rstrip('.')}. One cause behind them "
                           f"all is likelier than {len(members)} separate "
                           "faults."),
                # One cause is likelier than N faults, and which change
                # stops it is not in the error: no edit is offered, so the
                # card is not marked as one brAIn can fix (#1686).
                "headline": (f"{len(members)} automations stop at the same "
                             "error"),
                "fix": "Ask brAIn to find the cause they share: one repair "
                       "is likely to clear every one of them. Or dismiss "
                       "this if they do what you want.",
                "severity": ("serious" if any(
                    not (f["failed"] == 1 and len(f["rows"]) > 1)
                    for f in members) else "warning"),
                "fixable": False,
                "entity_id": entity_ids[0],
                "evidence": (evidence_for(entity_ids, "ended in this error",
                                          limit=12)
                             + evidence_for(ids, "named in the error")),
                "items": entity_ids,
            })
            continue
        for f in members:
            item, rows, last, failed = (f["item"], f["rows"], f["last"],
                                        f["failed"])
            # What a Wrong on it is about (`trace_cause`, #1664).
            out.append({**_failed_row(house, item, rows, last, failed,
                                      down=f["down"]),
                        "cause": f["cause"]})
    return out


def _failed_row(house: House, item: dict, rows: list[dict], last: dict,
                failed: int, down: list[str] | None = None) -> dict:
    """One automation's failed-run row. Its `text` is the key it has always
    been filed under; what the household reads is `headline` (what the
    automation is for, and what it cannot reach) and `shown_detail` (one
    plain sentence of cause), with Core's own words under Technical (#1640,
    #1670). Fixable only with an edit brAIn worked out (`step_edit`), and the
    button says what that edit does (#1686)."""
    path = last.get("last_step")
    error, ids = _plain_error(house, last.get("error"))
    step = step_words(house, item, path)
    stopped = stopped_words(house, item, path, str(last.get("error") or ""))
    targeted = _failed_player(house, item, path, stopped)
    player = player_words(house, targeted)
    meaning = house_words.known_log_meaning(error)
    later = _steps_after(_config_for(house, item), path)
    blip = failed == 1 and len(rows) > 1
    change = {} if blip or player else _step_change(
        house, item, path, stopped, later, str(last.get("error") or ""))
    tally = (f" {failed} of its last {len(rows)} runs ended in an error."
             if len(rows) > 1 else
             " It is the only run Home Assistant still keeps.")
    what = purpose(house, item)
    who = change.get("who") or (stopped or {}).get("who") or ""
    headline = (f"{what} can't reach {who}" if who else
                f"{what} stops before it finishes")
    cause = (f"It stopped {step}" if step else "It stopped partway")
    cause += (f": {meaning}." if meaning else
              ": Home Assistant refused that step." if error else ".")
    row = {
        "text": f"{_label_of(item)} failed the last time it ran",
        "headline": headline[:1].upper() + headline[1:],
        "detail": (f"On {when(_trace_start(last))}"
                   + (f", {step}" if step else "")
                   + (f": {meaning} (Home Assistant said: "
                      f"{error[:300].rstrip('.')})." if meaning and
                      error else
                      f": {error[:300].rstrip('.')}." if error else
                      ": the run ended in an error.")
                   + (f" {stopped['said']}" if stopped else "")
                   + (f" {player['said']}" if player else "")
                   + tally),
        "shown_detail": (cause
                         + (f" {stopped['said']}" if stopped else "")
                         + (f" {player['said']}" if player else "")
                         + tally),
        "fix": change.get("said") or _trace_fix(item, stopped, failed,
                                                len(rows), player),
        # A single failure among clean runs is most often something
        # transient (a device that did not answer once); a player that
        # answers now and failed once is not even that.
        "severity": ("info" if player and not player["offline"]
                     and blip else "warning" if blip else "serious"),
        "fixable": bool(change),
        "entity_id": item["entity_id"],
        "touches": touches(house, item, _walk_step(_config_for(house, item),
                                                   path)),
    }
    if down:
        # What it called was not answering (#1754): the row asks about the
        # device and its network, offers no edit to the automation, and is
        # not serious. `text` stays the key.
        row.update(_down_words(house, item, down, step, tally))
        row["headline"] = row["headline"][:1].upper() + row["headline"][1:]
        row["severity"] = "warning"
        # Letting the later steps run past it is still a change worth
        # offering for a device that is off on purpose; nothing else is.
        if (change.get("edit") or {}).get("do") != "carry_on":
            change = {}
        if change:
            row["fix"] += (" Or let the steps after it run even when it "
                           "does not answer.")
        row["fixable"] = bool(change)
    if change:
        row["step_edit"] = change["edit"]
        row["fix_label"] = change["label"]
    if error:
        row["technical"] = [f"Home Assistant said: {error[:180]}"]
    if ids:
        row["evidence"] = evidence_for(ids, "named in the error")
    if change.get("evidence"):
        row["evidence"] = row.get("evidence", []) + change["evidence"]
    if len(rows) > 1 and failed == len(rows) and not down:
        # Every run Home Assistant keeps failed: the automation's own trace
        # is the measurement, so a rule's record of Wrongs about OTHER
        # reports does not hold this one back (`triage._record_held`).
        row["_evidence"] = (f"its own runs back it: all {failed} of its "
                            "last runs failed")
    return row


# Core keeps five traces per automation by default, so a motion-triggered
# rule with a night-only condition fills its whole window with daytime
# `failed_conditions` runs in an hour — every one of them true, and the
# automation working exactly as written. What says the condition really
# never lets it act is `last_triggered`, which Core sets only once the
# conditions have PASSED and the actions run (`action_script.
# last_triggered`). A rule whose actions ran inside this window is a rule
# whose condition passes; one quiet for longer than it is worth a sentence.
CONDITION_PASSED_DAYS = 14


def _polls(trig: dict) -> bool:
    """A trigger that fires on a clock or at startup rather than on news:
    a `time_pattern`, Home Assistant starting (`homeassistant` / `start`,
    or the `homeassistant_start` event)."""
    kind = _trigger_kind(trig)
    if kind == "time_pattern":
        return True
    if kind == "homeassistant":
        return str(trig.get("event") or "").lower() == "start"
    if kind == "event":
        return "homeassistant_start" in {
            str(t) for t in listify(trig.get("event_type"))}
    return False


def _tests_a_hold(conditions) -> bool:
    """One of these conditions, all of which have to hold, is that an
    entity has been in a state for a length of time."""
    for cond in listify(conditions):
        if not isinstance(cond, dict):
            continue
        kind = str(cond.get("condition") or "").lower()
        if (kind == "state" and cond.get("for")) or (
                kind == "and" and _tests_a_hold(cond.get("conditions"))):
            return True
    return False


def _guard_conditions(config: dict) -> bool:
    """The condition tests one entity's state, or a time window, and
    nothing else (`and` blocks read through); or, with whatever else, that
    something has been one way for a while (`for:`), which on a clock is a
    time limit: the version of an auto-off a restart cannot make forget
    (`automation_design.restart_forgets` asks for it)."""
    raw = config.get("conditions")
    if raw is None:
        raw = config.get("condition")
    pending = list(listify(raw))
    entities: set[str] = set()
    seen = 0
    if _tests_a_hold(pending):
        return True
    while pending:
        cond = pending.pop()
        if not isinstance(cond, dict):
            return False
        kind = str(cond.get("condition") or "").lower()
        if kind == "and":
            pending.extend(listify(cond.get("conditions")))
            continue
        if kind == "state":
            ids = [str(e) for e in listify(cond.get("entity_id"))]
            if not ids:
                return False
            entities.update(ids)
        elif kind != "time":
            return False
        seen += 1
    return seen > 0 and len(entities) <= 1


def _polled_guard(config) -> bool:
    """An interlock: an automation that wakes on a clock (or at startup)
    and acts only while one thing holds. Its condition failing on nearly
    every run is the design — the guard is re-checked every minute so the
    action happens the minute it is allowed — and a card saying it "cannot
    act" was marked Wrong every time it was shown."""
    if not isinstance(config, dict):
        return False
    return (any(_polls(t) for t in _triggers(config))
            and _guard_conditions(config))


def _condition_words(house: House, node) -> str:
    """The condition a run stopped at, in a few plain words ("Kitchen being
    on"), or "" where the config no longer holds it or it cannot be said."""
    if not isinstance(node, dict):
        return ""
    kind = str(node.get("condition") or "").lower()
    ids = [str(e) for e in listify(node.get("entity_id"))]
    names = join_names([house.label(e) for e in ids], limit=3) if ids else ""
    if kind == "state" and names:
        want = join_names([str(x) for x in listify(node.get("state"))], limit=3)
        return f"{names} being {want}" if want else f"the state of {names}"
    if kind == "numeric_state" and names:
        return f"{names} being within its range"
    if kind == "time":
        return "the time of day or the weekday it allows"
    if kind in ("sun", "zone"):
        return f"the {kind} condition"
    if kind == "template":
        return "its template condition"
    return f"its {kind} condition" if kind else ""


def _condition_cycle_days(config, node) -> float:
    """How long a condition's own cycle is: a weekday is a week, a month
    or a season is a year, anything else a day. A condition cannot be said
    never to pass over less than one turn of that cycle."""
    text = json.dumps(node if isinstance(node, dict) else
                      (config.get("conditions") if config.get("conditions")
                       is not None else config.get("condition")),
                      default=str)
    if _SEASONAL_RE.search(text):
        return float(SEASONAL_DAYS)
    if "weekday" in text or "now().weekday" in text or "isoweekday" in text:
        return 7.0
    return 1.0


def condition_never_passes(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    configs = {str(c.get("id")): c for c in (snap.get("automations") or [])
               if isinstance(c, dict) and c.get("id") is not None}
    out = []
    for item in _traced(house):
        if item["kind"] != "Automation":
            continue
        if _polled_guard(configs.get(item["key"].split(".", 1)[1])):
            continue
        eid = item["entity_id"]
        rows = _runs_on_current_definition(snap, item["key"])
        if len(rows) < CONDITION_MIN_RUNS:
            continue
        if not all(str(r.get("script_execution") or "") == "failed_conditions"
                   for r in rows):
            continue
        state = house.states.get(eid) or {}
        if state.get("state") == "off":
            continue
        last_ran = (state.get("attributes") or {}).get("last_triggered")
        # One that has never run is as old as its registry entry: a rule made
        # yesterday for an empty house has not had its day yet.
        ran_age = age_days(last_ran or (house.registry.get(eid) or {})
                           .get("created_at"), now)
        if ran_age is not None and ran_age < CONDITION_PASSED_DAYS:
            continue
        config = configs.get(item["key"].split(".", 1)[1]) or {}
        node = _walk_step(config, rows[-1].get("last_step"))
        # Over how many days: from the oldest run Core kept to now. Shorter
        # than the condition's own cycle (a weekday, a season) is "has not
        # passed yet", which every condition says until its day comes.
        first = min((_trace_start_ts(r) for r in rows if _trace_start_ts(r)),
                    default=0.0)
        days = max(1, int((now - first) // DAY)) if first else 0
        if first and (now - first) / DAY < _condition_cycle_days(config, node):
            continue
        if not house.should_report(eid, "auto.condition_never_passes"):
            continue
        # No hold through ANOTHER automation's Wrong here: a condition that
        # never passes is a fault in this automation's own config (a typo
        # in a state), and the one beside it waiting on the same kind of
        # trigger may be the leak valve's.
        which = _condition_words(house, node)
        out.append({
            "text": f"{_label_of(item)} triggers but its condition never "
                    "passes",
            "detail": f"Every one of its last {len(rows)} runs"
                      + (f" over {days} day{'s' if days != 1 else ''}"
                         if days else "")
                      + f" (most recently {when(_trace_start(rows[-1]))}) "
                      "stopped at the condition"
                      + (f", {which}" if which else "")
                      + ", and "
                      + (f"its actions last ran on {when(last_ran)}."
                         if last_ran else "its actions have never run.")
                      + " It is alive and cannot act.",
            "fix": "Change the condition to a state or value those "
                   "entities actually reach, or remove it — it is probably "
                   "comparing against one that never occurs.",
            "severity": "warning",
            "fixable": True,
            "entity_id": eid,
        })
    return out


def _skips_silently(config) -> bool:
    """The author said dropped triggers are intended.

    `max_exceeded: silent` is the documented way to say "a trigger that
    arrives while I am still running should be dropped without a word";
    Core upper-cases the value (`SILENT`), people write it lower-case, and
    either is the same promise. Telling that author their automation
    "keeps being skipped" is reporting the setting back to them as a fault.
    """
    if not isinstance(config, dict):
        return False
    return str(config.get("max_exceeded") or "").strip().lower() == "silent"


# A step that makes a run last on purpose: while it waits, a trigger that
# arrives is ignored, and what the wait was timing is timed from the first.
_WAIT_KEYS = ("delay", "wait_template", "wait_for_trigger", "repeat")


def _actions(config: dict) -> list:
    raw = config.get("actions")
    if raw is None:
        raw = config.get("action")
    return listify(raw)


def _waits(config: dict) -> bool:
    return any(any(k in node for k in _WAIT_KEYS)
               for node in _steps_in(_actions(config)))


def _same_on_repeat(config: dict) -> bool:
    """Whether running this automation's actions again straight after a run
    lands the house where the run already put it: no wait, no toggle, and
    nothing read off the trigger that started it. A trigger ignored while
    such a run was going made no difference."""
    if _waits(config):
        return False
    for node in _steps_in(_actions(config)):
        service = str(node.get("action") or node.get("service") or "")
        if service.endswith(".toggle"):
            return False
    return "trigger." not in json.dumps(_actions(config), default=str)


def _after_wait(house: House, config: dict) -> str:
    """What the automation does once its first top-level wait is over
    ("turn off Hall light"), or ""."""
    steps = [s for s in _actions(config) if isinstance(s, dict)]
    for i, step in enumerate(steps):
        if any(k in step for k in _WAIT_KEYS):
            for later in steps[i + 1:]:
                doing = _doing(house, later)
                if doing:
                    return doing
            return ""
    return ""


def _running_at(ran: list[dict], at: float) -> dict | None:
    """The run that was going when a trigger was ignored at ``at``: the
    latest one started by then (and not finished before it, when Core
    recorded a finish)."""
    best = None
    for r in ran:
        start = _trace_start_ts(r)
        if start <= at and _trace_end_ts(r) >= at - LATER_RUN_SLACK_S:
            best = r
    return best


def already_running(snap: dict, now: float) -> list[dict]:
    """An automation that ignored a trigger because a run was still going,
    in the words of what did nothing (#2331): the press or the motion that
    was ignored, read off its triggers and runs, what it should have done,
    and one change offered as a fix — never the setting's YAML.

    A trigger ignored while a run of the SAME trigger was going, on an
    automation whose run lands the same result again (`_same_on_repeat`),
    changed nothing and is not counted. With a wait in the run and the
    same trigger, the change is to start over (the wait is timed from the
    latest); otherwise it is to handle each one in turn."""
    house = House(snap)
    configs = {str(c.get("id")): c for c in (snap.get("automations") or [])
               if isinstance(c, dict) and c.get("id") is not None}
    out = []
    for item in _traced(house):
        if item["kind"] != "Automation":
            continue
        config = configs.get(item["key"].split(".", 1)[1])
        if _skips_silently(config):
            continue
        eid = item["entity_id"]
        rows = _runs_on_current_definition(snap, item["key"])
        triggers = _triggers(config) if isinstance(config, dict) else []
        ran = [r for r in rows
               if str(r.get("script_execution") or "") != "failed_single"]
        same_result = isinstance(config, dict) and _same_on_repeat(config)
        recent = []
        again = 0
        fired: dict[int, int] = {}
        for r in rows:
            if str(r.get("script_execution") or "") != "failed_single":
                continue
            age = age_days(_trace_start(r), now)
            # `age is not None`, not `age or`: a trace from this very second
            # ages 0.0, which is false, and would drop the freshest evidence.
            if age is None or age > 1:
                continue
            which = _trace_fired(house, r, triggers) if triggers else -1
            if len(triggers) == 1 and which < 0 and not r.get("trigger"):
                which = 0
            busy = _running_at(ran, _trace_start_ts(r))
            busy_which = (_trace_fired(house, busy, triggers)
                          if busy is not None and triggers else -1)
            if len(triggers) == 1 and busy is not None and busy_which < 0 \
                    and not busy.get("trigger"):
                busy_which = 0
            if which >= 0 and which == busy_which:
                if same_result:
                    # The same trigger again while the same steps were
                    # already putting the house where they put it.
                    continue
                again += 1
            fired[which] = fired.get(which, 0) + 1
            recent.append(r)
        if len(recent) < ALREADY_RUNNING_MIN:
            continue
        if not house.should_report(eid, "auto.already_running"):
            continue
        alias = item["alias"]
        top = max(fired, key=lambda k: fired[k])
        named = 0 <= top < len(triggers)
        what = (_trigger_said(house, triggers[top], top + 1) if named
                else "what starts it")
        waits = isinstance(config, dict) and _waits(config)
        # Start over when most of what was ignored was the same trigger
        # again during a wait; otherwise handle each in turn.
        restart = waits and again * 2 >= len(recent)
        doing = [d for d in (_doing(house, n) for n in
                             (_actions(config) if isinstance(config, dict)
                              else [])) if d]
        after = _after_wait(house, config) if restart else ""
        detail = (f"{len(recent)} times in the last day, {what} did nothing "
                  f"(most recently {when(_trace_start(recent[-1]))}): "
                  f"{alias} was still "
                  + ("waiting" if waits else "running")
                  + " from the time before, and it ignores anything that "
                  "happens until it has finished.")
        if after:
            detail += (f" So it went on to {after} timed from the first "
                       "one, not the latest.")
        elif doing:
            detail += (" What it should have done then ("
                       f"{join_names(doing, limit=2)}) did not happen.")
        if restart:
            fix = ("Have it start over each time it is triggered, so the "
                   "wait is counted from the latest one: in its editor, "
                   "⋮ › Change mode › Restart.")
        else:
            fix = ("Have it handle each one in turn after the run before "
                   "has finished, so none is ignored: in its editor, "
                   "⋮ › Change mode › Queued.")
        out.append({
            # The key a person's answers are filed under: unchanged.
            "text": f"{_label_of(item)} keeps being skipped "
                    "because it is already running",
            "headline": (f"{what[0].upper()}{what[1:]} did nothing while "
                         f"{alias} was still running" if named else
                         f"{alias} ignored what started it while still "
                         "running"),
            "detail": detail,
            "fix": fix,
            "severity": "warning",
            "fixable": True,
            "entity_id": eid,
        })
    return out


# ---------------------------------------------------------------------------
# auto.never_fired / auto.forgotten_off
# ---------------------------------------------------------------------------

def _trigger_platforms(config: dict) -> set[str]:
    kinds: set[str] = set()
    for trig in listify(config.get("triggers") or config.get("trigger")):
        if isinstance(trig, dict):
            kind = trig.get("trigger") or trig.get("platform")
            if isinstance(kind, str):
                kinds.add(kind)
    return kinds


# brAIn's own automations — the playbooks, an accepted routine, an armed
# intent. `automation_writer.ID_PREFIX`, spelled here because this package
# stays importable without the panel (a test holds the two together).
BRAIN_PREFIX = "brain_"

# What an alarm automation watches. A smoke, gas, leak or CO response is
# DESIGNED never to fire in a healthy house, so "has never fired … or
# delete it" about one is the check telling somebody to remove the thing
# that would have woken them — and brAIn's own smoke, leak and freeze
# playbooks were exactly that, thirty days after somebody accepted them.
# By device class rather than by name: a detector declares what it is.
SAFETY_CLASSES = frozenset({"smoke", "gas", "moisture", "carbon_monoxide",
                            "safety"})
# A binary sensor's device trigger names the condition, not the class
# (`homeassistant/components/binary_sensor/device_trigger.py`): these are
# the "it went off" halves of the five classes above.
SAFETY_DEVICE_TRIGGERS = frozenset({"smoke", "gas", "moist", "co", "unsafe"})
# An alarm panel going to `triggered` is the same claim about a whole house.
SAFETY_DOMAINS = frozenset({"alarm_control_panel"})


def _resolve(house: House, ref: str) -> str:
    """An entity id, from either an entity id or a registry entry's `id`.

    A device trigger names its entity by the registry's own uuid since
    2023.x (`entity_id: 6a1b…`), which reads as an entity that does not
    exist if it is looked up as one.
    """
    if ref in house.states or ref in house.registry:
        return ref
    for row in house.entities:
        if str(row.get("id") or "") == ref and row.get("entity_id"):
            return str(row["entity_id"])
    return ref


def _watched(house: House, trig: dict) -> list[str]:
    """The entity ids one trigger names, under every key HA reads one from.

    `entity_id:` at the top of a `state`/`numeric_state`/`device` trigger,
    and `target: {entity_id: …}` — which is where HA 2026.7's
    purpose-specific triggers (`trigger: light.turned_on`, the editor's
    default) put it. An area, floor, label or device under `target:` is
    not resolved here: none of the callers would say anything true about
    "every light in the kitchen" from one of them.
    """
    out: list[str] = []
    raw = (trig.get("entity_id")
           if _trigger_kind(trig) in _STATE_TRIGGERS else None)
    target = trig.get("target")
    sources = [raw]
    if isinstance(target, dict):
        sources.append(target.get("entity_id"))
    for source in sources:
        for ref in listify(source):
            if isinstance(ref, str) and ref.strip():
                eid = _resolve(house, ref.strip())
                if eid not in out:
                    out.append(eid)
    return out


def _guards_safety(house: House, config: dict) -> bool:
    """Whether this automation answers a smoke, gas, leak or CO alarm."""
    for trig in _triggers(config):
        if (_trigger_kind(trig) == "device"
                and str(trig.get("domain") or "") == "binary_sensor"
                and str(trig.get("type") or "") in SAFETY_DEVICE_TRIGGERS):
            return True
        for eid in _watched(house, trig):
            if eid.split(".", 1)[0] in SAFETY_DOMAINS:
                return True
            attrs = (house.states.get(eid) or {}).get("attributes") or {}
            reg = house.registry.get(eid) or {}
            cls = (attrs.get("device_class") or reg.get("device_class")
                   or reg.get("original_device_class"))
            if str(cls or "") in SAFETY_CLASSES:
                return True
    return False


# A fault alarm is the same shape as a smoke alarm: it watches for a value
# that is wrong — a pump running far too long, drawing too much or too
# little, cycling too often — and tells somebody. It is DESIGNED never to
# fire in a healthy house, so "has never fired … or delete it" about one
# was marked Wrong every time. Read off the config, never the name: every
# trigger a threshold on a reading (`numeric_state` above or below, a
# template comparing one, a state held `for:` a while, a binary sensor
# going on, or off where on is the good state), and every action only a
# message.
NOTIFY_DOMAINS = frozenset({"notify", "persistent_notification"})
# A binary sensor whose "on" is the good state (power there, plugged in,
# connected): the alarm about one waits for it to go off.
GOOD_WHEN_ON = frozenset({"power", "plug", "connectivity"})
_QUIET_STEPS = frozenset({"delay", "wait_template", "wait_for_trigger",
                          "variables", "condition", "stop"})
_COMPARES = re.compile(r"[<>]=?|!=|==")


def _fault_trigger(house: House, trig: dict) -> bool:
    kind = _trigger_kind(trig)
    if kind == "numeric_state":
        return trig.get("above") is not None or trig.get("below") is not None
    if kind == "template":
        return bool(_COMPARES.search(str(trig.get("value_template") or "")))
    if kind == "state":
        if trig.get("for"):
            return True
        watched = _watched(house, trig)
        to = str(trig.get("to") if trig.get("to") is not None else "on")
        return bool(watched) and all(
            e.split(".", 1)[0] == "binary_sensor"
            and (to == "on" or (to == "off" and _failsafe_class(house, e)
                                in GOOD_WHEN_ON)) for e in watched)
    return False


def _only_notifies(steps) -> bool:
    """Whether every step of an action list only sends a message."""
    found = False
    for step in listify(steps):
        if not isinstance(step, dict):
            return False
        if "choose" in step or "if" in step or "parallel" in step \
                or "sequence" in step:
            branches = []
            for option in listify(step.get("choose")):
                if isinstance(option, dict):
                    branches.append(option.get("sequence"))
            branches += [step.get("then"), step.get("else"),
                         step.get("default"), step.get("sequence")]
            branches += list(listify(step.get("parallel")))
            for branch in branches:
                if branch is None:
                    continue
                if not _only_notifies(branch):
                    return False
                found = True
            continue
        service = str(step.get("action") or step.get("service") or "")
        if service:
            if notify_kinds.acts_in(service) not in NOTIFY_DOMAINS:
                return False
            found = True
            continue
        if step.get("domain") == "mobile_app" and step.get("type") == "notify":
            found = True
            continue
        if not set(step) & _QUIET_STEPS:
            return False
    return found


def _watches_a_fault(house: House, config: dict) -> bool:
    """Whether this automation is an alarm about an abnormal reading."""
    triggers = _triggers(config)
    if not triggers or not all(_fault_trigger(house, t) for t in triggers):
        return False
    return _only_notifies(config.get("actions") if config.get("actions")
                          is not None else config.get("action"))


# What an automation waits on that the house does not control: a sensor
# reading, the clock, the sun, a calendar, a zone. An automation that has not
# fired yet is waiting, which is not a fault, and a Wrong on one is a Wrong on
# every other automation waiting on the same kind of thing — for
# `never_fired` only, which never reaches an automation that answers an
# alarm (`_guards_safety`); a condition that never passes is that
# automation's own fault and is never held through another's Wrong.
OUTSIDE_TRIGGERS = frozenset({"state", "numeric_state", "time", "time_pattern",
                              "sun", "calendar", "zone", "template",
                              "geo_location", "device"})
# An automation written for a season or a date needs a year of history before
# "never fired" says anything.
SEASONAL_DAYS = 400
_SEASONAL_RE = re.compile(
    r"month|season|winter|summer|spring|autumn|holiday|christmas|vacation",
    re.I)


def _wait_shape(config) -> frozenset:
    """What each trigger waits on, as (kind, domain of what it watches),
    or an empty set when any trigger is of a kind that is not outside news
    (a button, an event, a webhook: the house's own to cause)."""
    if not isinstance(config, dict):
        return frozenset()
    shape = set()
    triggers = _triggers(config)
    for trig in triggers:
        kind = _trigger_kind(trig)
        if kind not in OUTSIDE_TRIGGERS:
            return frozenset()
        ids = [str(e) for e in listify(trig.get("entity_id"))]
        shape.add((kind, tuple(sorted({domain_of(e) for e in ids if "." in e}))))
    return frozenset(shape)


def _wrong_on_same_wait(house: House, config: dict, check_id: str) -> str:
    """The Wrong the household gave this check about ANOTHER automation that
    waits on the same kind of thing, or "" — the answer to one is the
    answer to the class (an alarm for a binary sensor that has not changed,
    a rule for a season that has not come)."""
    shape = _wait_shape(config)
    answers = house.snap.get("answers")
    if not shape or not isinstance(answers, dict):
        return ""
    for item in _automations(house):
        eid = item["entity_id"]
        row = (answers.get(eid) or {}).get(check_id) if eid else None
        if (isinstance(row, dict) and int(row.get("wrong") or 0) >= 1
                and _wait_shape(item["config"]) == shape):
            return item["alias"]
    return ""


# What fires only when somebody does something or something rare happens:
# a helper a person sets by hand, a button, an event entity (a remote's
# press), a scene, an update, a timer or counter somebody starts.
RARE_STATE_DOMAINS = frozenset({
    "input_boolean", "input_select", "input_number", "input_text",
    "input_datetime", "input_button", "button", "event", "scene", "update",
    "timer", "counter"})


def _rare_trigger(house: House, trig: dict) -> bool:
    """Whether one trigger waits on something that may rightly not happen
    for months: an event of any kind (`RARE_TRIGGERS`), a calendar, a
    device trigger that is an integration's event (a remote's button, not
    an entity's state: its `domain` is the integration, not an entity
    domain the house has), or a state of a helper, button or event entity
    (`RARE_STATE_DOMAINS`) — by the trigger's structure, never its name."""
    kind = _trigger_kind(trig)
    if kind in RARE_TRIGGERS or kind == "calendar":
        return True
    if kind == "device":
        domain = str(trig.get("domain") or "").lower()
        return bool(domain) and domain not in house.known_domains
    if "." in kind:
        # HA 2026's purpose-built triggers (`button.pressed`, `light.turned_on`).
        return kind.split(".", 1)[0] in RARE_STATE_DOMAINS
    if kind in ("state", "numeric_state"):
        watched = _watched(house, trig)
        return bool(watched) and all(domain_of(e) in RARE_STATE_DOMAINS
                                     for e in watched)
    return False


# What a failsafe waits on (#1859): an alarm panel (an escalation), the
# weather (a weather entity, or a reading of wind or rain), or a state held
# for a while by something the same automation then switches back (an
# auto-stop). Each is designed to go months without happening, so "has
# never fired" about one is the check asking somebody to delete a safety
# net. Decided from the trigger's kind, the watched entity's domain and
# device class, and what the actions act on, never the alias; and never
# for a trigger whose entity is missing, which is a real fault.
ESCALATION_DOMAINS = frozenset({"alarm_control_panel"})
WEATHER_DOMAINS = frozenset({"weather"})
WEATHER_CLASSES = frozenset({"wind_speed", "precipitation",
                             "precipitation_intensity"})


def _missing(house: House, eid: str) -> bool:
    return eid not in house.states and eid not in house.registry


def _failsafe_class(house: House, eid: str) -> str:
    attrs = (house.states.get(eid) or {}).get("attributes") or {}
    reg = house.registry.get(eid) or {}
    return str(attrs.get("device_class") or reg.get("device_class")
               or reg.get("original_device_class") or "")


def _failsafe_trigger(house: House, trig: dict, acts_on: set[str]) -> bool:
    """Whether one trigger is a failsafe's (above), by its structure."""
    kind = _trigger_kind(trig)
    if kind.split(".", 1)[0] in ESCALATION_DOMAINS:
        # HA 2026's purpose-built `alarm_control_panel.triggered`, whatever
        # its target names (an area reads as no entity here).
        watched = _watched(house, trig)
        return not any(_missing(house, e) for e in watched)
    if kind not in ("state", "numeric_state"):
        return False
    watched = _watched(house, trig)
    if not watched or any(_missing(house, e) for e in watched):
        return False
    if all(domain_of(e) in ESCALATION_DOMAINS | WEATHER_DOMAINS
           or _failsafe_class(house, e) in WEATHER_CLASSES for e in watched):
        return True
    # An auto-stop: held in a state for a while, and the automation acts on
    # the very thing it watched.
    return bool(trig.get("for")) and any(e in acts_on for e in watched)


def _waits_on_rare_things(house: House, config) -> bool:
    """Every trigger of this automation is a rare one (`_rare_trigger`) or
    a failsafe's (`_failsafe_trigger`)."""
    triggers = _triggers(config) if isinstance(config, dict) else []
    if not triggers:
        return False
    actions = config.get("actions")
    acts_on = house.entity_refs(config.get("action") if actions is None
                                else actions)
    return all(_rare_trigger(house, t) or _failsafe_trigger(house, t, acts_on)
               for t in triggers)


def _needs_a_year(config) -> bool:
    text = json.dumps(config, default=str)
    return bool(_SEASONAL_RE.search(text)) or "calendar" in _trigger_platforms(
        config)


def never_fired(snap: dict, now: float) -> list[dict]:
    from . import automation_design  # noqa: PLC0415 — it imports this module
    house = House(snap)
    # Marked Wrong twice, the latest a Wrong: the check stands down whole
    # (`House.stand_down`), each automation it would have named said on
    # the trail with the count.
    stood = house.stand_down("auto.never_fired")
    out = []
    for item in _automations(house):
        eid = item["entity_id"]
        state = house.states.get(eid) if eid else None
        if not state or state.get("state") != "on":
            continue
        # brAIn's own: a playbook is meant to wait for the bad night, and
        # every other one was accepted on a card that already said what it
        # was for. brAIn advising its own removal is two halves of one
        # add-on arguing in front of somebody.
        if item["id"].startswith(BRAIN_PREFIX):
            continue
        if _guards_safety(house, item["config"]):
            continue
        if _watches_a_fault(house, item["config"]):
            continue
        attrs = state.get("attributes") or {}
        if attrs.get("last_triggered"):
            continue
        reg = house.registry.get(eid) or {}
        age = age_days(reg.get("created_at"), now)
        if age is None or age < NEVER_FIRED_DAYS:
            continue
        if _needs_a_year(item["config"]) and age < SEASONAL_DAYS:
            continue
        if _waits_on_rare_things(house, item["config"]):
            continue
        # It wakes on a clock and acts only while one thing holds: it runs
        # all day, and "never fired" is Core counting only the runs that
        # got past the condition.
        if _polled_guard(item["config"]):
            continue
        # A lock or close-up rule that cannot match as it is written is
        # said once, by the check that can say why.
        if automation_design.cannot_go_off(house, item, now):
            continue
        if not house.should_report(eid, "auto.never_fired"):
            continue
        other = _wrong_on_same_wait(house, item["config"], "auto.never_fired")
        if other:
            house.gave_up("auto.never_fired", [{"entity_id": eid}],
                          f"you marked “{other}” wrong, and this waits on the "
                          "same kind of thing", kind="explained")
            continue
        if stood:
            house.gave_up("auto.never_fired", [{"entity_id": eid}],
                          stood["reason"], kind="stand_down")
            continue
        out.append({
            "text": f"{_label('Automation', item)} has never fired",
            "detail": f"Enabled since {when(reg.get('created_at'))} and its "
                      "trigger has not happened once.",
            "fix": "Point the trigger at something that happens in this "
                   "house, or delete the automation if it is no longer "
                   "wanted.",
            "severity": "info",
            "fixable": False,
            "entity_id": eid,
        })
    return out


def forgotten_off(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    out = []
    for item in _automations(house):
        eid = item["entity_id"]
        state = house.states.get(eid) if eid else None
        if not state or state.get("state") != "off":
            continue
        age = age_days(state.get("last_changed"), now)
        if age is None or age < FORGOTTEN_OFF_DAYS:
            continue
        if not house.should_report(eid, "auto.forgotten_off"):
            continue
        out.append({
            "text": f"{_label('Automation', item)} has been switched off "
                    "for a long time",
            # A restart of Home Assistant stamps `last_changed` afresh.
            "detail": "Off since at least "
                      f"{when(state.get('last_changed'))}. "
                      "Automations get disabled to debug something and "
                      "forgotten.",
            "fix": "Turn it back on, or delete it if it is not coming back.",
            "severity": "info",
            "fixable": True,
            "entity_id": eid,
        })
    return out


# ---------------------------------------------------------------------------
# auto.duplicate / auto.blueprint_missing
# ---------------------------------------------------------------------------

def _signature(config: dict) -> str:
    body = {k: config.get(k) for k in
            ("triggers", "trigger", "conditions", "condition", "actions", "action")
            if config.get(k) is not None}
    return json.dumps(body, sort_keys=True, default=str)


def duplicate(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    seen: dict[str, dict] = {}
    out = []
    for item in _automations(house):
        sig = _signature(item["config"])
        if sig == "{}":
            continue
        first = seen.get(sig)
        if first is None:
            seen[sig] = item
            continue
        if not house.should_report(item["entity_id"], "auto.duplicate"):
            continue
        off = [i for i in (first, item) if (house.states.get(i["entity_id"])
                                            or {}).get("state") == "off"]
        out.append({
            "text": f"{_label('Automation', item)} is a copy of "
                    f"'{first['alias']}'",
            "detail": "Same triggers, conditions and actions. "
                      + ("Both run every "
                         "time, which doubles notifications and races on "
                         "anything that toggles." if not off else
                         "One of them is switched off, so only the other "
                         "runs." if len(off) == 1 else
                         "Both are switched off, so neither runs."),
            "fix": "Delete one, or change what makes them different.",
            "severity": "info",
            "fixable": True,
            "entity_id": item["entity_id"],
        })
    return out


def blueprint_missing(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    base = snap.get("blueprints_dir") or ""
    if not base:
        return []
    out = []
    for kind, items, sub in (("Automation", _automations(house), "automation"),
                             ("Script", _scripts(house), "script")):
        for item in items:
            use = item["config"].get("use_blueprint")
            path = use.get("path") if isinstance(use, dict) else None
            if not isinstance(path, str) or not path:
                continue
            if os.path.isfile(os.path.join(base, sub, path)):
                continue
            if not house.should_report(item["entity_id"],
                                       "auto.blueprint_missing"):
                continue
            out.append({
                "text": f"{_label(kind, item)} uses a blueprint that is "
                        "missing",
                "detail": f"blueprints/{sub}/{path} is not there. Home "
                          "Assistant reported this once at startup and has "
                          "been quiet since.",
                "fix": "Re-import the blueprint, or rebuild the automation "
                       "without it.",
                "severity": "serious",
                "fixable": False,
                "entity_id": item["entity_id"],
            })
    return out


# ---------------------------------------------------------------------------
# auto.trigger_unavailable — the automation is fine, its trigger is dead
# ---------------------------------------------------------------------------

# Trigger kinds whose top-level `entity_id` is the entity they watch. A
# `time` or `event` trigger names no entity, and a `device` trigger names
# one by its registry id (see `_resolve`). HA 2026.7's purpose-specific
# triggers (`light.turned_on`) name theirs under `target:` instead, which
# `_watched` reads for every kind.
_STATE_TRIGGERS = frozenset({"state", "numeric_state", "device"})


def _triggers(config: dict) -> list[dict]:
    """The trigger blocks, under either of the two keys HA accepts."""
    raw = config.get("triggers")
    if raw is None:
        raw = config.get("trigger")
    return [t for t in listify(raw) if isinstance(t, dict)]


def _trigger_kind(trig: dict) -> str:
    # 2024.10 renamed `platform:` to `trigger:` and kept both working.
    return str(trig.get("platform") or trig.get("trigger") or "").lower()


def _waits_on_unavailable(trig: dict) -> bool:
    """A state trigger written to fire as its entity goes away (`to:
    unavailable`) or comes back (`from: unavailable`). Its entity being
    unavailable is the moment it is built for, not a trigger gone dead:
    "tell me when the freezer plug drops off" has already fired, and
    "turn the porch light on when the sensor is back" is waiting for
    exactly that."""
    if _trigger_kind(trig) != "state":
        return False
    return any(str(v).strip().lower() == "unavailable"
               for key in ("to", "from") for v in listify(trig.get(key)))


def trigger_unavailable(snap: dict, now: float) -> list[dict]:
    """An automation whose trigger watches an entity that is not reporting.

    This is the failure with no symptom: nothing errors, no trace is
    written, the automation simply never fires again — and the automation
    is switched on, so every list says it is fine. It is deliberately
    separate from `dev.unavailable`, which reports the *device*: that row
    says a sensor is down, this one says which automation stopped working
    because of it, and only the second answers "why did the hallway light
    stop coming on".
    """
    house = House(snap)
    from . import network  # noqa: PLC0415 — the one "not in use" reader
    out = []
    for item in _automations(house):
        state = (house.states.get(item["entity_id"]) or {}).get("state")
        if state == "off":
            continue  # a switched-off automation is auto.forgotten_off's
        broken: dict[str, float] = {}
        retired: dict[str, str] = {}
        # Whether something else can still start it: a trigger that watches
        # no entity (a time, an event), one watching an entity that is
        # there and answering or a whole area or device, or one written
        # for an entity going away or coming back.
        starts = False
        for trig in _triggers(item["config"]):
            if _disabled(trig):
                continue
            watched = _watched(house, trig)
            target = trig.get("target")
            starts = starts or not watched or any(
                (house.states.get(e) or {}).get("state")
                not in (None, "unavailable") for e in watched) or (
                isinstance(target, dict)
                and any(v for k, v in target.items() if k != "entity_id"))
            if _waits_on_unavailable(trig):
                starts = True
                continue
            for eid in watched:
                if "." not in eid:
                    continue
                st = house.states.get(eid)
                if st is None:
                    continue  # a missing entity is auto.dead_ref's
                if st.get("state") != "unavailable":
                    continue
                age = age_days(st.get("last_changed"), now)
                if age is None or age < TRIGGER_DEAD_DAYS:
                    continue
                # Stop watching on its device (`House.unwatched`): no check
                # speaks about it again, a tidy-up included.
                said = house.unwatched(eid, "auto.trigger_unavailable")
                if said:
                    house.gave_up("auto.trigger_unavailable",
                                  [{"entity_id": eid, "text": item["alias"]}],
                                  said["text"], kind="exception")
                    continue
                # A device the household disabled, labelled or said is not
                # in use, on any card about any of its entities (#1331), or
                # one offline past `TRIGGER_RETIRED_DAYS`: its trigger going
                # quiet is not a fault, and the row offers to take the
                # trigger out instead.
                since = house.stretch_began(eid)
                offline = max(age, (now - since) / DAY if since else 0.0)
                if network.not_in_use(house, house.device_of(eid), eid):
                    retired[eid] = "you said its device is not in use"
                elif offline >= TRIGGER_RETIRED_DAYS and not house._never_covered(
                        eid, "auto.trigger_unavailable"):
                    # Never a safety sensor (leak, smoke, CO, a protected
                    # entity): time offline alone does not retire it.
                    retired[eid] = f"offline for {_days(offline)}"
                else:
                    broken[eid] = age
        if not broken and not retired:
            continue
        leftover = _leftover(house, item)
        if leftover:
            # An automation Home Assistant does not run cannot fire with or
            # without its trigger (#1331): a leftover config is not a rule
            # whose trigger stopped it.
            house.gave_up("auto.trigger_unavailable",
                          [{"entity_id": item["entity_id"]
                            or next(iter(broken or retired)),
                            "text": item["alias"]}],
                          leftover, kind="explained")
            continue
        subject = item["entity_id"] or sorted(broken or retired)[0]
        if not house.should_report(subject, "auto.trigger_unavailable"):
            continue
        if not broken:
            out.append(_retired_trigger_row(house, item, subject, retired))
            continue
        names = sorted(broken)
        said = [f"{house.label(e)} has been unavailable for "
                f"{_days(broken[e])}" for e in names]
        out.append({
            "text": f"{_label('Automation', item)} is triggered by an "
                    "entity that is not reporting",
            "detail": _sentence(join_names(said) + (
                f", so {'it' if len(names) == 1 else 'they'} cannot start "
                "this automation. Whatever else starts it is not affected."
                if starts else
                ", so this automation cannot fire. It is switched on, so "
                "nothing else will tell you.")),
            "fix": "Fix or replace the device behind that entity, or point "
                   "the trigger at one that works."
                   + (" " + _retired_fix(house, retired) if retired else ""),
            # A leak or smoke sensor that starts nothing is serious however
            # many others are still listened to.
            "severity": "serious" if not starts or any(
                house._never_covered(e, "auto.trigger_unavailable")
                for e in names) else "warning",
            "fixable": True,
            "entity_id": subject,
            "evidence": evidence_for(names, "unavailable for days"),
        })
    return out


def _retired_fix(house: House, retired: dict[str, str]) -> str:
    """The change a tidy-up row proposes: take these triggers out."""
    which = join_names([f"{house.label(e)} ({e})" for e in sorted(retired)])
    many = len(retired) > 1
    return (f"Remove the trigger{'s' if many else ''} on {which} from this "
            "automation and keep the rest of it as it is. If it has no "
            "other trigger, turn the automation off rather than deleting "
            "it.")


def _retired_trigger_row(house: House, item: dict, subject: str,
                         retired: dict[str, str]) -> dict:
    """An automation whose only dead triggers are on devices out of use.

    Not a fault: the household put the device away (or nobody has missed
    it for `TRIGGER_RETIRED_DAYS`). The row is a proposal — Fix it plans
    the edit read-only and only Apply on that plan changes the automation,
    through the action gate — and its own text, so a Wrong on it is the
    owner declining the tidy-up for good (`should_report` on the subject).
    """
    names = sorted(retired)
    said = [f"{house.label(e)} ({retired[e]})" for e in names]
    return {
        "text": f"{_label('Automation', item)} is triggered by a device "
                "that is no longer in use",
        "detail": _sentence(join_names(said) + ", so this trigger cannot "
                            "fire. Nothing changes unless you apply the "
                            "plan."),
        "fix": _retired_fix(house, retired),
        "severity": "info",
        "stakes": "low",
        "fixable": True,
        "entity_id": subject,
        "evidence": evidence_for(names, "out of use"),
    }


def _days(age: float) -> str:
    whole = max(int(age), 1)
    return f"{whole} day" + ("" if whole == 1 else "s")


def _leftover(house: House, item: dict) -> str:
    """Why an automation's config is a leftover Home Assistant does not run,
    or "": no automation entity registered for its id, none live, or one
    Home Assistant only restored (nothing provides it)."""
    eid = item.get("entity_id") or ""
    if not eid:
        # A YAML automation with no `id` is valid and runs, and has no
        # registry entry to match: only a config WITH an id that no
        # registered automation carries is a leftover. A registry that
        # could not be read names nothing either.
        if not item.get("id") or not any(
                e.get("platform") == "automation" for e in house.entities):
            return ""
        return "no automation in Home Assistant comes from this config"
    st = house.states.get(eid)
    if st is None:
        return "Home Assistant does not run this automation"
    attrs = st.get("attributes") or {}
    if st.get("state") == "unavailable" or attrs.get("restored"):
        return "this automation is left over: nothing provides it"
    return ""


# ---------------------------------------------------------------------------
# auto.overridden — an automation a person keeps undoing
# ---------------------------------------------------------------------------

# Three in a day. Once is a one-off, twice is a coincidence; three times
# in one day is somebody fighting their house, and it is the one finding
# on this list that nothing else in Home Assistant can see — the
# automation ran, nothing errored, and the light is off.
OVERRIDE_MIN = 3
# And three of WHAT. A count with nothing under it is not evidence: three
# undos of a rule that ran three times is a rule that is wrong for this
# house, and three undos of one that ran three hundred is a person having
# an unusual Tuesday. The first shipped without this and reported both
# identically, which is the shape of finding people learn to ignore.
OVERRIDE_RATE = 0.25
# A rate needs something to be a rate OF. Below this many runs the share
# is one or two events deciding it — 3 of 3 is 100% and says nothing more
# than the count already did — so the floor above carries it alone.
RATE_MIN_RUNS = 8

# Two automations undoing each other. Lower than OVERRIDE_MIN because
# nobody is choosing to do this: a person overriding a rule twice may
# simply have changed their mind, while two rules that have disagreed
# twice will disagree every time their triggers land in that order.
CONFLICT_MIN = 2
# What counts as the household explaining a conflict: an answer or a rule
# given on this check, on `auto.overridden` (who changes the entity's state
# by hand), or a rule about anything on the entity (`*`, which "Stop
# watching this" writes). Never a reason given on an unrelated check.
CONFLICT_EXPLAINS = frozenset({"auto.conflict", "auto.overridden", "*"})
# A second rule landing this soon after the first is a RACE: both answered
# the same moment (two automations on one trigger), and which one wins is
# the order Core happened to run them in. Anything slower in one direction
# only is a sequence somebody built — see `conflicting`.
RACE_S = 5.0
# Two undos of one pair on one entity this close together are the two rules
# answering the same moment over and over — a loop, the rules fighting —
# rather than each answering its own trigger (`conflicting`).
FIGHT_S = 60.0
# Two rules that both run on a clock and contradict each other this soon
# after one another are a schedule that disagrees with itself: "heating on
# at 06:30" and "heating off at 06:30:30" — a fight that recurs a day apart,
# so neither the race nor the loop window sees it. The miner reads a day
# (`snapshot.LOGBOOK_HOURS`), which holds one run of a daily schedule, so
# the configs are the evidence it recurs: one such undo files the pair.
SCHEDULE_S = 300.0
# Trigger platforms that are a clock rather than something happening.
CLOCK_TRIGGERS = frozenset({"time", "sun", "time_pattern"})


def _override_history() -> dict[str, list[dict]]:
    """The ledger, grouped. Empty on a dev checkout, or a fresh install.

    Read here rather than carried in the snapshot because it is the one
    thing on this check that is not about the window the snapshot covers
    — and a snapshot key that meant "unavailable" would stop
    `clear_resolved` clearing rows the acute half is perfectly able to
    answer for.
    """
    try:
        import override_ledger  # noqa: PLC0415 — the package stays
        # importable without the panel on the path; see checks/baseline.py
        return override_ledger.by_automation(override_ledger.load())
    except Exception as exc:  # noqa: BLE001 — no ledger is no history,
        # which is a real state on a fresh install and never a failure.
        log.debug("override ledger unreadable: %s", exc)
        return {}


def _override_pattern(rows: list[dict], now: float) -> dict | None:
    """The shape of a run of overrides, or None when there isn't one.

    ``now`` is the pass's own clock, not the wall clock: the recency gate
    that stops a fixed automation being reported for eight more weeks has
    to age from the same instant every other check in the pass does.
    """
    if not rows:
        return None
    try:
        import baselines  # noqa: PLC0415
        import override_ledger  # noqa: PLC0415

        tz, _name = baselines.house_timezone()
        return override_ledger.pattern(rows, tz, now)
    except Exception as exc:  # noqa: BLE001 — a pattern is an extra
        # sentence on a finding, never a reason to lose the finding.
        log.debug("override pattern unavailable: %s", exc)
        return None


def _pattern_sentence(shape: dict | None) -> str:
    """The half that teaches — *when* is the condition the rule is missing."""
    if not shape:
        return ""
    bits = []
    if "from_hour" in shape:
        bits.append(f"between {shape['from_hour']:02d}:00 and "
                    f"{shape['to_hour']:02d}:00")
    if shape.get("when_days"):
        bits.append(f"only on {shape['when_days']}")
    if not bits:
        return ""
    return (" Almost always " + " and ".join(bits)
            + f" ({shape['events']} times over {shape['days']} days).")


def _names_said(names: list[str]) -> str:
    """Every name, numbered ones merged ("Porch light 1 and 2"), while
    they fit a sentence: never "and N more" for a list that fits (#1334)."""
    merged = merged_names(names)
    return join_names(merged, limit=max(1, len(merged)))


def _overridden_names(house: House, entities: list[str]) -> list[str]:
    """What was put back, one name a device (#1266).

    Two entities of one device are one light to the person undoing it, and
    an id Home Assistant numbered for a collision (`light.porch_2` beside
    `light.porch`) is the same thing registered twice: both read as one
    name, never "Porch light, Porch light".
    """
    present = set(entities)
    names: list[str] = []
    for eid in entities:
        base = re.sub(r"_\d+$", "", eid)
        if base != eid and base in present:
            eid = base
        device = house.device_of(eid)
        name = house.device_name(device) if device else house.label(eid)
        if name.lower() not in {n.lower() for n in names}:
            names.append(name)
    return names


def _offered_conditions(snap: dict, history: dict, now: float) -> dict:
    """`automation entity -> conditions.build object`: the one condition
    the Proposals tab offers (or refuses, with its reason) for each
    automation the ledger holds, built by the same producer the pass runs
    after the findings, so the finding names exactly the change the card
    carries. Empty when it cannot be read."""
    try:
        import automation_writer  # noqa: PLC0415 — see `_override_history`
        import baselines  # noqa: PLC0415
        import conditions  # noqa: PLC0415

        tz, _name = baselines.house_timezone()
        rows = [r for past in history.values() for r in past]
        found = conditions.build(snap, rows, tz, now,
                                 automation_writer.protected_patterns())
    except Exception as exc:  # noqa: BLE001 — the finding stands without it
        log.debug("conditions unavailable: %s", exc)
        return {}
    return {str((o.get("automation") or {}).get("entity_id") or ""): o
            for o in found}


def _proposal_state(offer: dict) -> str:
    """Where the offered change stands: "open", "answered", "full" (the
    Proposals tab has no room for it yet) or "new" (offered after this
    pass). "" when the store cannot be read."""
    try:
        import proposals  # noqa: PLC0415 — see `_override_history`

        key = proposals.key_for(offer)
        rows = proposals.listing()
        for row in rows:
            if row.get("key") == key:
                return ("open" if row.get("status") in proposals.OPEN_STATUSES
                        else "answered")
        if key in proposals.settled_keys():
            return "answered"
        if sum(1 for r in rows if r.get("status")
               in proposals.OPEN_STATUSES) >= proposals.MAX_OPEN:
            return "full"
        return "new"
    except Exception as exc:  # noqa: BLE001
        log.debug("proposals unreadable: %s", exc)
        return ""


def _band_words(shape: dict) -> str:
    days = {"weekdays": " on weekdays", "weekends": " on weekend days"}.get(
        str(shape.get("when_days") or ""), "")
    return (f"between {shape['from_hour']:02d}:00 and "
            f"{shape['to_hour']:02d}:00{days}")


# How long before a person's undo the run they undid can have started: the
# action miner's own window (`actions.OVERRIDE_WINDOW_S`).
UNDO_WINDOW_S = 900.0
# Z-Wave Central Scene's value for a press, said as the press it is.
_KEY_PRESSED_RE = re.compile(r"^KeyPressed(\d)x$")
_PRESS_COUNT = {2: "a double press", 3: "a triple press",
                4: "four presses", 5: "five presses"}


def _press_words(trig: dict) -> str:
    """Which press an event or device trigger waits for ("a double press",
    "the “toggle” press"), or "" when it does not say."""
    data = trig.get("event_data") if isinstance(trig.get("event_data"),
                                                dict) else {}
    value = str(data.get("value") or "")
    m = _KEY_PRESSED_RE.match(value)
    if m:
        return _PRESS_COUNT.get(int(m.group(1)), f"{m.group(1)} presses")
    if value == "KeyPressed":
        return "a single press"
    if value.startswith("KeyHeld"):
        return "a long press"
    command = str(data.get("command") or "")
    if command:
        return f"the “{state_words(command)}” press"
    said = " ".join(w for w in (str(trig.get("subtype") or ""),
                                str(trig.get("type") or "")) if w)
    return f"the “{state_words(said)}” press" if said else ""


def _trigger_said(house: House, trig: dict, place: int) -> str:
    """One trigger in a household's words: what it waits for and on what
    ("a double press on Hall switch", "Hall motion turning on", "the clock
    at 07:00"). ``place`` is its position in the editor, the words when
    nothing else says what it is."""
    kind = _trigger_kind(trig)
    data = trig.get("event_data") if isinstance(trig.get("event_data"),
                                                dict) else {}
    device = (house.devices.get(str(trig.get("device_id") or ""))
              or house.devices.get(str(data.get("device_id") or "")))
    where = house.device_name(device) if device else ""
    ids = _watched(house, trig)
    if _is_press(house, trig):
        press = _press_words(trig) or "a press"
        # Which button, by its device, else by the entity it watches.
        where = where or join_names([house.label(e) for e in ids], limit=2)
        return f"{press} on {where}" if where else press
    watched = [house.label(e) for e in ids]
    if watched:
        what = join_names(watched, limit=3)
        # A threshold in its sensor's unit, a temperature in the house's
        # (#2046): "going below 0" on a °F probe is not freezing.
        units = {str(((house.states.get(e) or {}).get("attributes") or {})
                     .get("unit_of_measurement") or "") for e in ids}
        unit = (units.pop() if len(units) == 1 and not trig.get("attribute")
                and not trig.get("value_template") else "")
        for key, words in (("above", "going above"), ("below", "going below")):
            if isinstance(trig.get(key), (int, float)):
                return f"{what} {words} {numfmt.quantity(trig[key], unit)}"
        to = trig.get("to")
        if isinstance(to, (str, int, float)) and str(to) != "":
            return f"{what} turning {state_words(to)}"
        return f"{what} changing"
    if kind == "time" and isinstance(trig.get("at"), str) \
            and re.match(r"^\d{1,2}:\d{2}", trig["at"]):
        return f"the clock at {trig['at'][:5]}"
    if kind == "sun" and trig.get("event"):
        return state_words(trig["event"])
    if kind == "homeassistant":
        return "Home Assistant starting"
    if where:
        return f"something on {where}"
    return f"trigger number {place} in its editor"


def _trace_fired(house: House, trace: dict, triggers: list[dict]) -> int:
    """Which of ``triggers`` started this run (its index), or -1. Core's
    description of a run's trigger names the entity or the event type it
    fired on, and exactly one trigger has to watch that one."""
    said = str(trace.get("trigger") or "")
    if not said:
        return -1
    hits = []
    for i, trig in enumerate(triggers):
        refs = set(_watched(house, trig))
        refs |= {str(t) for t in listify(trig.get("event_type")) if t}
        if any(re.search(r"(?<![\w.])" + re.escape(r) + r"(?![\w])", said)
               for r in refs):
            hits.append(i)
    return hits[0] if len(hits) == 1 else -1


def _override_cause(snap: dict, house: House, subject: str,
                    undos: list[dict]) -> str:
    """What to change on an automation people keep undoing when the undos
    keep to no hours, read off its own settings and its recent runs: the
    trigger that started the undone runs where its run history says (or its
    only trigger), and what it did to the thing put back — and, when its
    settings cannot be read, that brAIn could not read them.

    ``undos`` are the person's undos: `actions.find_overrides` rows (``ts``,
    ``after_s``, the entity and both states) and the ledger's (no
    ``after_s``: the run is then the last one inside `UNDO_WINDOW_S`).
    """
    # The day's undos are in the ledger too once a pass has recorded them:
    # one undo, counted once (the day's copy kept, it carries ``after_s``).
    once: dict[tuple, dict] = {}
    for u in undos or ():
        if isinstance(u, dict):
            once.setdefault((int(float(u.get("ts") or 0)),
                             u.get("entity_id")), u)
    undos = list(once.values())
    latest = max((u for u in undos if u.get("entity_id")),
                 key=lambda u: float(u.get("ts") or 0), default=None)
    thing = (house.label(str(latest["entity_id"])) if latest
             else "what it controls")
    set_to = state_words((latest or {}).get("from_state") or "")
    put_to = state_words((latest or {}).get("to_state") or "")
    same = len({(u.get("entity_id"), u.get("from_state"), u.get("to_state"))
                for u in undos or () if u.get("entity_id")}) == 1
    did = (f"{'each time' if same else 'the last time'} it turned {thing} "
           f"{set_to} and it was put back {put_to}"
           if set_to and put_to else "")
    cid = str(((house.states.get(subject) or {}).get("attributes") or {})
              .get("id") or "")
    cfg = _config_for(house, {"key": f"automation.{cid}"}) if cid else None
    if not isinstance(cfg, dict):
        return ("brAIn could not read this automation's settings, so it "
                "cannot say which trigger or step is wrong. In its editor, "
                f"look at the step that turns {thing} {set_to or 'on or off'}.")
    triggers = _triggers(cfg)
    fired: dict[int, int] = {}
    undone: set[float] = set()
    if len(triggers) > 1 and isinstance(snap.get("traces"), dict):
        runs = [_short(r) for r in _traces_for(snap, f"automation.{cid}")]
        for undo in undos:
            at = float(undo.get("ts") or 0) - float(undo.get("after_s") or 0)
            ran = [r for r in runs
                   if at - UNDO_WINDOW_S <= _trace_start_ts(r) <= at + 5]
            if not at or not ran:
                continue
            run = max(ran, key=_trace_start_ts)
            if _trace_start_ts(run) in undone:
                continue        # another thing the same run had moved
            undone.add(_trace_start_ts(run))
            i = _trace_fired(house, run, triggers)
            if i >= 0:
                fired[i] = fired.get(i, 0) + 1
    tail = f", and {did}" if did else ""
    if len(triggers) == 1:
        said = _trigger_said(house, triggers[0], 1)
        return (f"It runs on one trigger, {said}{tail}. Change what it does "
                f"to {thing} in its editor.")
    if fired:
        which, count = max(fired.items(), key=lambda kv: kv[1])
        said = _trigger_said(house, triggers[which], which + 1)
        runs_said = ("the undone run" if len(undone) == 1 else
                     f"{count} of the {len(undone)} undone runs")
        return (f"{_sentence(said)} started {runs_said}{tail}. Change that "
                "trigger in its editor.")
    why = (f"its run history does not say which of its {len(triggers)} "
           "triggers started the undone runs" if triggers else
           "brAIn could read no trigger in it")
    lead = f"{_sentence(did)}; {why}" if did else _sentence(why)
    return f"{lead}. Change what it does to {thing} in its editor."


def _override_fix(shape: dict | None, offer: dict | None,
                  cause: str = "", state: str | None = None) -> str:
    """One concrete condition, and what to press for it (#1266).

    The condition is the one `conditions.build` offers as a change on the
    Proposals tab, where Approve writes it through the automation writer
    and Dismiss leaves the automation as it is; nothing is changed from
    here. Where no condition can be offered the sentence says which one
    fits and why it is not offered; with no time pattern it is ``cause``
    (`_override_cause`). ``state`` is `_proposal_state`'s, when the caller
    has read it; an answered offer files no row at all (`overridden`).
    """
    if offer and offer.get("config") and not offer.get("refused"):
        title = str(offer.get("title") or "")
        state = _proposal_state(offer) if state is None else state
        where = ("will be in Needs you once there is room"
                 if state == "full" else "is in Needs you")
        return (f"brAIn suggests one condition: “{title}”. It {where}: "
                "Apply adds it to the automation, Ignore leaves the "
                "automation as it is.")
    if shape and "from_hour" in shape:
        said = (f"The condition it is missing: do not run "
                f"{_band_words(shape)}.")
        if offer and offer.get("refused"):
            return (f"{said} brAIn cannot offer it as a change: "
                    f"{str(offer['refused']).replace('`', '')}.")
        return (f"{said} Add it in the automation's editor: brAIn offers it "
                "as a change only when the undos keep to weekdays or to "
                "weekends.")
    # No time condition fits or is offered: what fires the automation, or
    # what it does, read off its settings and its runs (`_override_cause`),
    # never the category "the trigger or what it does", nor a list of the
    # times the undos happened with a promise of a condition later.
    return cause


def overridden(snap: dict, now: float) -> list[dict]:
    """Automations whose work a person has undone repeatedly today.

    Read off the action miner's overrides rather than recomputed here: the
    window, the "the state has to actually differ" rule and the one-undo-
    per-move rule all live in ``actions.find_overrides`` and there must
    not be a second copy of them. One press that put back all a run did is
    counted once (``actions.occasions``), and so is the run.
    """
    import actions  # noqa: PLC0415 — see `_override_history`
    mined = snap.get("actions") or {}
    groups = {}
    for undo in actions.occasions(mined.get("overrides")):
        o = undo[0]
        if o.get("by_cause") != "automation":
            continue
        key = o.get("by") or o.get("by_name") or ""
        if not key:
            continue
        g = groups.setdefault(key, {"name": o.get("by_name") or key,
                                    "count": 0, "entities": [], "last": 0.0,
                                    "undos": []})
        g["count"] += 1
        g["undos"].extend(undo)
        g["entities"].extend(e for e in (r["entity_id"] for r in undo)
                             if e not in g["entities"])
        g["last"] = max(g["last"], *(r.get("ts") or 0.0 for r in undo))

    moves = mined.get("moves") or {}
    history = _override_history()
    house = House(snap)
    offers: dict | None = None
    out = []
    # A rule every trigger of which is a press is somebody's hand with a
    # rule in between (`_relays`): undoing what it did is the person changing
    # their mind, and there is no rule of its own to be wrong for the house.
    pressed = _relays(house)[0]

    # Two routes in, and the second is the one that matters most. The
    # acute case is a bad evening; the chronic one is somebody putting
    # the same thing back once a day for a month, which never reaches
    # three in any single day and so was invisible to the first version
    # of this check entirely.
    keys = sorted(set(groups) | set(history))
    for key in keys:
        g = groups.get(key)
        past = history.get(key) or []
        acute = bool(g) and g["count"] >= OVERRIDE_MIN
        if acute:
            # The denominator. An automation that ran often and was undone
            # a few times is a person; one undone a quarter of the time is
            # a rule that does not fit this house. Below RATE_MIN_RUNS the
            # share is one event either way, so the count stands alone.
            ran = int(moves.get(key) or 0)
            if ran >= RATE_MIN_RUNS and g["count"] / ran < OVERRIDE_RATE:
                acute = False
        shape = _override_pattern(past, now)
        if not acute and not shape:
            continue

        name = (g or {}).get("name") or (past[0].get("by_name") if past else key)
        entities = sorted((g or {}).get("entities")
                          or {r["entity_id"] for r in past if r.get("entity_id")})
        last = max((g or {}).get("last") or 0.0,
                   float(shape["last"]) if shape else 0.0)

        subject = key if key.startswith("automation.") else ""
        if subject in pressed:
            continue
        if subject and not house.should_report(subject, "auto.overridden"):
            continue
        if acute:
            ran = int(moves.get(key) or 0)
            said = (f"{g['count']} of the {ran} times it acted"
                    if ran >= g["count"] else f"{g['count']} times")
            lead = f"{said} in the last day"
        else:
            lead = (f"{shape['events']} times across {shape['days']} "
                    "different days")
        if offers is None:
            offers = _offered_conditions(snap, history, now)

        offer = offers.get(subject or key)
        offered = bool(offer and offer.get("config")
                       and not offer.get("refused"))
        state = _proposal_state(offer) if offered else ""
        if state == "answered":
            # The household already answered the one change brAIn offered
            # for it on the Proposals tab: a card saying so, and that the
            # automation is as they left it, asks them for nothing (#1409).
            continue
        out.append({
            # Stable across runs: every number in here moves, so they all
            # live in `detail` and the store can refresh them in place.
            "text": f"You keep undoing what '{name}' does",
            "detail": (lead + ", on "
                       + _names_said(_overridden_names(house, entities))
                       + f". The last was {when(last)}."
                       + _pattern_sentence(shape)
                       + " The automation is working; it is doing the wrong "
                         "thing for this house."),
            "fix": _override_fix(
                shape, offer,
                cause=("" if (shape and "from_hour" in shape)
                       or (offer and offer.get("config")
                           and not offer.get("refused"))
                       else _override_cause(
                           snap, house, subject,
                           ((g or {}).get("undos") or []) + list(past))),
                state=state if offered else None),
            "severity": "info",
            "fixable": False,
            "entity_id": subject,
        })
    return out


# What a person pressing something looks like from inside an automation's
# trigger. Event types a button, a remote, a tag or a phone's notification
# action fires on the bus (Z-Wave Central Scene arrives as a value
# notification), the integration trigger platforms that carry the same
# thing, and the words a device trigger's `type` uses for a press
# (`remote_button_short_press`, `event.value_notification.central_scene`).
# A guess made where being wrong is cheap — a rule wrongly read as a
# person's hand costs one conflict nobody was told about, and the other way
# round is a card about somebody's wall switch disagreeing with them.
PRESS_EVENT_TYPES = frozenset({
    "zwave_js_value_notification", "zha_event", "deconz_event", "hue_event",
    "lutron_caseta_button_event", "shelly.click", "homematic.keypress",
    "tag_scanned", "ios.action_fired", "mobile_app_notification_action",
})
PRESS_PLATFORMS = frozenset({"zwave_js.value_notification", "zwave_js.event",
                             "tag"})
PRESS_DEVICE_WORDS = ("press", "click", "central_scene", "scene_activation",
                      "button", "remote_")
# Entities whose state changing IS somebody pressing. An `event` entity is
# a button, a doorbell or a motion event (EventDeviceClass); the last is a
# sensor, not a hand.
PRESS_DOMAINS = frozenset({"event", "input_button"})


def _is_press(house: House, trig: dict) -> bool:
    kind = _trigger_kind(trig)
    if kind in PRESS_PLATFORMS:
        return True
    if kind == "event":
        types = {str(t) for t in listify(trig.get("event_type"))}
        return bool(types) and types <= PRESS_EVENT_TYPES
    if kind == "device":
        said = (str(trig.get("type") or "") + " "
                + str(trig.get("subtype") or "")).lower()
        if any(word in said for word in PRESS_DEVICE_WORDS):
            return True
    watched = _watched(house, trig)
    if not watched:
        return False
    for eid in watched:
        if eid.split(".", 1)[0] not in PRESS_DOMAINS:
            return False
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        if str(attrs.get("device_class") or "") == "motion":
            return False
    return True


def _automation_entity(house: House, item: dict) -> str:
    if item["entity_id"]:
        return item["entity_id"]
    cid = item["id"]
    for eid, st in house.states.items():
        if (eid.startswith("automation.") and cid
                and str((st.get("attributes") or {}).get("id") or "") == cid):
            return eid
    return ""


def _sets(config: dict) -> set[str]:
    """The entity ids an automation's actions name as targets.

    Read through `shadow.would_do`, the one walk of an action list that
    knows every spelling a target has (and `choose` branches); an area
    or device target names no entity and adds nothing.
    """
    try:
        import shadow  # noqa: PLC0415 — see `_override_history`
        calls = shadow.would_do(config)
    except Exception as exc:  # noqa: BLE001 — no feeds is the old answer
        log.debug("actions could not be read: %s", exc)
        return set()
    return {e for c in calls for e in (c.get("entity_id") or ())
            if isinstance(e, str) and "." in e}


def _relays(house: House) -> tuple[set[str], dict[str, set[str]],
                                   dict[str, set[str]]]:
    """Which rules a person sets off, what every rule is triggered by,
    and what every rule sets.

    The first set is the automations whose every trigger is a press: their
    moves are a person's. The first map is what `actions.find_conflicts`
    needs to see a person one hop further back (a mode picked in the UI);
    the second is what lets it see one rule handing over to another (a
    rule setting the selector the next rule is triggered by). Empty when
    the configs could not be read, which is the miner's own answer.
    """
    pressed: set[str] = set()
    watches: dict[str, set[str]] = {}
    feeds: dict[str, set[str]] = {}
    for item in _automations(house):
        eid = _automation_entity(house, item)
        if not eid:
            continue
        trigs = _triggers(item["config"])
        if trigs and all(_is_press(house, t) for t in trigs):
            pressed.add(eid)
        seen = {w for t in trigs for w in _watched(house, t) if "." in w}
        if seen:
            watches[eid] = seen
        sets = _sets(item["config"])
        if sets:
            feeds[eid] = sets
    return pressed, watches, feeds


def _conflicts(snap: dict, house: House) -> list[dict]:
    """The miner's conflicts, with a person's hand through a rule taken out.

    The same `actions.find_conflicts` the miner ran — one implementation of
    the window and the must-differ rule — given what only the configs know.
    """
    mined = snap.get("actions") or {}
    rows = mined.get("conflicts") or []
    moves = mined.get("actions")
    if not moves:
        return rows
    pressed, watches, feeds = _relays(house)
    if not pressed and not watches:
        return rows
    try:
        import actions  # noqa: PLC0415 — see `_override_history`
        return actions.find_conflicts(moves, relayed=pressed, triggers=watches,
                                      feeds=feeds)
    except Exception as exc:  # noqa: BLE001 — the miner's answer stands
        log.debug("conflicts could not be re-read: %s", exc)
        return rows


def _clock_rules(house: House) -> set[str]:
    """The automations every trigger of which is a clock (`CLOCK_TRIGGERS`).
    One whose config cannot be read is not among them."""
    out: set[str] = set()
    for item in _automations(house):
        eid = _automation_entity(house, item)
        trigs = _triggers(item["config"])
        if eid and trigs and all(_trigger_kind(t) in CLOCK_TRIGGERS
                                 for t in trigs):
            out.add(eid)
    return out


def _contradictions(conflicts, clock: set[str]) -> list[dict]:
    """The undos that are two rules contradicting each other (`conflicting`):
    a race, both undos of a loop, or a schedule that disagrees with itself
    (marked `scheduled`)."""
    rows = sorted((c for c in conflicts or ()
                   if isinstance(c, dict) and c.get("first")
                   and c.get("second")),
                  key=lambda c: float(c.get("ts") or 0.0))
    last: dict[tuple, int] = {}
    keep: dict[int, dict] = {}
    for i, c in enumerate(rows):
        ts = float(c.get("ts") or 0.0)
        after = c.get("after_s")
        after = float(after) if after is not None else None
        where = (tuple(sorted((c["first"], c["second"]))), c.get("entity_id"))
        prev = last.get(where)
        last[where] = i
        if after is not None and after <= RACE_S:
            keep[i] = c
        if prev is not None and 0 <= ts - float(rows[prev].get("ts") or 0.0) \
                <= FIGHT_S:
            keep[i] = c
            keep.setdefault(prev, rows[prev])  # a loop, its first undo too
        if (c["first"] in clock and c["second"] in clock
                and after is not None and after <= SCHEDULE_S):
            keep[i] = {**c, "scheduled": True}
    return [keep[i] for i in sorted(keep)]


# How far either side of a logged move a rule's run may have started or
# finished and still be the run that made it: Core stamps the trace and the
# state change from the same clock, a moment apart.
TRACE_SLACK_S = 2.0


def _traces_back(snap: dict, house: House, moves) -> bool:
    """Whether the two rules' own traces show each of them running when the
    logbook says it moved the entity, for at least one undo of the pair.

    The miner attributes a state change to an automation by the logbook's
    context; a trace is Core's own record of that rule running. A run of
    each rule spanning its move (the first's at ``ts - after_s``, the
    second's at ``ts``) is the measurement; a trace Core no longer holds
    (it keeps five a rule) or a house whose traces could not be read backs
    nothing.
    """
    keys = {item["entity_id"]: item["key"] for item in _traced(house)}

    def ran_at(rule: str, at: float) -> bool:
        key = keys.get(rule)
        if not key:
            return False
        return any(_trace_start_ts(r) - TRACE_SLACK_S <= at
                   <= _trace_end_ts(r) + TRACE_SLACK_S
                   for r in _traces_for(snap, key))

    for c in moves or ():
        ts = float(c.get("ts") or 0.0)
        first_at = ts - float(c.get("after_s") or 0.0)
        if (ts and ran_at(str(c.get("first") or ""), first_at)
                and ran_at(str(c.get("second") or ""), ts)):
            return True
    return False


def conflicting(snap: dict, now: float) -> list[dict]:
    """Two automations that keep undoing each other.

    The failure with two working automations in it. Both ran, neither
    errored, and the entity is in whichever state the later trigger left
    it — so which one "wins" depends on the order two triggers happened
    to fire in, which is not a thing anybody designed. No check that
    reads Core can see it and no trace shows it, because nothing went
    wrong in either run.

    Read off `actions.find_conflicts` rather than recomputed here, the
    same reason `overridden` reads `find_overrides`: the window, the
    must-differ rule and the one-undo-per-move rule have one home.

    **A sequence is not a fight, and it was most of what this reported.**
    "Motion turns the hall light on" and "no motion for two minutes turns
    it off" put the light back every single time, inside the window, in
    different states, from different rules — and that is two automations
    doing exactly what they were written to do. So were sunset-on and
    bedtime-off, and a fan that another rule stops after ten minutes. The
    producer scorecard read 3 of 4 marked Wrong, which is the Findings tab
    saying this rule is wrong about this house. What makes a disagreement
    is that NEITHER rule reliably has the last word: the pair has undone
    each other in **both** directions, or the second answered within
    `RACE_S` — the same trigger reaching two rules, where which one wins is
    the order Core ran them in. A one-way pair slower than that is a
    sequence somebody built and says nothing, whatever the count.

    **And both directions is not a fight either** (#812, #852): "lights off
    at eleven" and "motion turns the hall light on" undo each other in both
    directions on most evenings, each answering its own trigger minutes
    apart, and that was most of the Wrongs on this rule in one house. What
    makes two rules CONTRADICT is that they answer the same moment with
    different states: an undo inside `RACE_S` (one trigger, two rules), or
    a loop — the pair undoing each other again on the same entity within
    `FIGHT_S` of the last undo (the loop's first undo counts too). And a
    schedule that disagrees with itself: two rules that both run only on a
    clock, the second undoing the first inside `SCHEDULE_S` — filed on one,
    because a day of logbook holds one run of a daily schedule and the
    configs say it runs again tomorrow. Two rules answering different
    triggers are left out at any spacing. A pair is filed on
    `CONFLICT_MIN` contradictions, or one scheduled one: one clash over a
    whole room of lights is one of them (``actions.occasions``).
    """
    import actions  # noqa: PLC0415 — see `_override_history`
    house = House(snap)
    pairs: dict[tuple, dict] = {}
    for clash in actions.occasions(
            _contradictions(_conflicts(snap, house), _clock_rules(house))):
        c = clash[0]
        first, second = c["first"], c["second"]
        # A pair is a pair whichever way round it happened this time —
        # keyed unordered, or A-undoes-B and B-undoes-A count as two
        # separate disagreements between the same two rules.
        key = tuple(sorted((first, second)))
        # The miner's name first, then the house's: the id only when
        # neither has one, because a row naming an id the house could have
        # named is a sentence nobody reads aloud.
        names = {first: _named(c.get("first_name"), first, house),
                 second: _named(c.get("second_name"), second, house)}
        p = pairs.setdefault(key, {"names": names, "count": 0,
                                   "entities": [], "last": 0.0,
                                   "scheduled": False})
        p["names"].update(names)
        p.setdefault("moves", []).extend(clash)
        p["count"] += 1
        p["scheduled"] = p["scheduled"] or any(r.get("scheduled") for r in clash)
        p["entities"].extend(e for e in (r["entity_id"] for r in clash)
                             if e not in p["entities"])
        p["last"] = max(p["last"], *(r.get("ts") or 0.0 for r in clash))

    out = []
    # While the household's record stands this check down (#1078), a pair
    # is filed only when the two rules' own traces back the miner: each
    # was running at the moment the logbook says it moved the entity.
    stood = house.stand_down("auto.conflict", now)
    for key, p in sorted(pairs.items()):
        if p["count"] < CONFLICT_MIN and not p["scheduled"]:
            continue
        rules = [k for k in key if k.startswith("automation.")]
        subject = rules[0] if rules else ""
        if (stood and subject
                and not any(house._never_covered(e, "auto.conflict")
                            for e in [*p["entities"], *rules])
                and not _traces_back(snap, house, p.get("moves") or ())):
            house.gave_up("auto.conflict", [{"entity_id": subject}],
                          "the two rules' run history does not show both "
                          "running when the entity moved; "
                          + stood["reason"], kind="stand_down")
            continue
        # A Wrong is written under BOTH rules (the evidence below), and
        # asked of both: the row is filed under whichever sorts first, so
        # asking only that one let the rule somebody keeps answering about
        # come back under every new partner it was filed beside.
        # What a Wrong on it is about (#1664): these two rules over these
        # entities. The same two rules fighting over another light, or one
        # of them fighting a third, is a new disagreement.
        cause = "|".join(key) + "|" + ",".join(sorted(p["entities"]))
        if any(not house.should_report(r, "auto.conflict", cause)
               for r in rules):
            continue
        # What the two rules fight over, explained by the household: a Wrong
        # with a reason, or a correction, given about THIS — on a conflict
        # report, on a hand-override report, or a rule about anything on
        # that entity or its device (`CONFLICT_EXPLAINS`). A reason given on
        # another check (a battery, a reading) is about that report, and
        # read under any check it quietened a real fight between two rules.
        explained = next(((e, said) for e in [*sorted(p["entities"]), *rules]
                          for said in [house.owner_explained(
                              e, CONFLICT_EXPLAINS, cause=cause)] if said),
                         None)
        if explained:
            house.gave_up("auto.conflict", [{"entity_id": subject}],
                          f"you explained {house.label(explained[0])}: "
                          f"{explained[1]['text']}", kind="explained")
            continue
        a, b = (p["names"].get(k, k) for k in key)
        out.append({
            "text": f"'{a}' and '{b}' keep undoing each other",
            "detail": (("Once" if p["count"] == 1
                        else f"{p['count']} times") + " in the last day, on "
                       + join_names([house.label(e)
                                     for e in sorted(p["entities"])])
                       + f". The last was {when(p['last'])}. Both ran and "
                       + ("neither failed — both run on a schedule, minutes "
                          "apart, so one undoes the other every time it "
                          "comes round."
                          if p["scheduled"] else
                          "neither failed — which one wins depends on the "
                          "order their triggers happen to fire in, so the "
                          "result is different from one day to the next.")),
            "fix": ("Decide which one should own "
                    + join_names([house.label(e)
                                  for e in sorted(p["entities"])])
                    + " and give the other a condition that stands down, "
                      "or merge them into one automation with the "
                      "decision written out."),
            "severity": "warning",
            "fixable": False,
            "entity_id": subject,
            "cause": cause,
            "evidence": [{"entity": r, "value": "one of the two rules",
                          "when": ""} for r in rules],
        })
    return out


# ---------------------------------------------------------------------------
# auto.second_responder — something else answers as brAIn in Minecraft (#675)
# ---------------------------------------------------------------------------

# brAIn's companion answers every family line in BRUH Minecraft's chat
# itself. An automation or script a house wired before it (or beside it)
# that also speaks as the companion, or hands the game's chat to a
# conversation agent, is a second voice under the same name: one says "I
# can't" while the other does it. Matched on what the config says, not on
# what it might do: a call to the companion's own say service, a console
# `tellraw`/`say` whose words carry the companion's name, or a rule
# triggered by the game's chat event that calls `conversation.process`.
GAME_CHAT_EVENTS = ("bruh_minecraft_chat",)
_COMPANION_SAY = "bruh_minecraft.companion_say"
_CONSOLE_SERVICES = ("bruh_minecraft.rcon_command", "bruh_minecraft.say")
_CONVERSATION = ("conversation.process",)


def _calls(config) -> list[tuple[str, dict]]:
    """(service, its data) for every action step in a config."""
    out = []
    for node in walk(config):
        if not isinstance(node, dict):
            continue
        service = node.get("action") or node.get("service")
        if isinstance(service, str) and "." in service:
            data = node.get("data") if isinstance(node.get("data"), dict) else {}
            out.append((service.strip().lower(), data))
    return out


def _hears_game_chat(config: dict) -> bool:
    for trig in _triggers(config):
        events = listify(trig.get("event_type"))
        if any(isinstance(e, str) and e.strip().lower() in GAME_CHAT_EVENTS for e in events):
            return True
    return False


def _speaks_as(text: str, names: set[str]) -> bool:
    words = set(re.findall(r"[a-z0-9_]+", text.lower()))
    return bool(words & names)


def _second_voice(config: dict, names: set[str]) -> str:
    """How this config answers in the game as the companion, in words, or ""."""
    calls = _calls(_enabled_only(config))
    for service, data in calls:
        if service == _COMPANION_SAY:
            return "it speaks through brAIn's own say action in the game"
        if service in _CONSOLE_SERVICES:
            text = " ".join(str(v) for v in data.values() if isinstance(v, str))
            said = text.strip().lower()
            if (said.startswith(("tellraw", "say", "/tellraw", "/say"))
                    or service.endswith(".say")) and _speaks_as(text, names):
                return "it sends chat to the game under brAIn's name"
    if _hears_game_chat(config) and any(s in _CONVERSATION for s, _ in calls):
        return "it hands the game's chat to a voice assistant, which answers too"
    return ""


def second_responder(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    name = " ".join(str(snap.get("assistant_name") or "").split()) or "brAIn"
    names = {name.lower(), "brain"} | {w for w in re.findall(r"[a-z0-9_]+", name.lower())
                                         if len(w) >= 3}
    out = []
    for kind, items in (("Automation", _automations(house)),
                        ("Script", _scripts(house))):
        for item in items:
            how = _second_voice(item["config"], names)
            if not how:
                continue
            if not house.should_report(item["entity_id"], "auto.second_responder"):
                continue
            out.append({
                # The key, as it has always been filed: a Wrong, a done or
                # a mute on it is matched on these words.
                "text": f"Two things answer as {name} in the game: {_label(kind, item)}",
                # What is shown over it (#1267): brAIn's own words say
                # "brAIn", and every surface says the house's name there
                # (`personality.speak`), so the headline and the detail
                # never name the assistant twice, nor a stale name.
                "headline": f"Two things answer as brAIn in the game: {_label(kind, item)}",
                "detail": (f"{_sentence(how)}, while brAIn already answers every family "
                           "line in the game itself. Players get two answers that can "
                           f"disagree — one says it can't do something and the other does "
                           "it — and only brAIn's answer follows the family list and who "
                           "may control the house."),
                "fix": (f"Turn {_label(kind, item)} off, or delete it: brAIn "
                        "already hears the game's chat and answers it."),
                "severity": "warning",
                "fixable": True,
                "entity_id": item["entity_id"],
            })
    return out


# ---------------------------------------------------------------------------
# auto.wrong_integration — an integration's action sent to what it does not
# control (a Z-Wave command to a lock another integration provides)
# ---------------------------------------------------------------------------

def _connected_through(house: House, eid: str) -> str:
    """"connected through SwitchBot" for an entity, or "" when the
    registry does not say."""
    plat = _platform(house, eid)
    return f"connected through {spell_integration(plat)}" if plat else ""


def _wrong_change(house: House, item: dict, found: dict) -> dict:
    """The one edit a wrong-integration step's card offers: take the
    strangers out of the step while something else is left for it or the
    automation has other steps (`drop`), else switch the step off and keep
    it in the file (`disable`) — the automation is retired, not deleted,
    and says why."""
    cfg = item["config"]
    node = _walk_step(cfg, found["path"])
    doing = _doing(house, node) or "do its job"
    names = join_names([house.label(e) for e in found["entities"]]
                       + [house.device_name(house.devices[d])
                          for d in found["devices"] if d in house.devices],
                       limit=3)
    plural = len(found["entities"]) + len(found["devices"]) > 1
    base = {"id": item["id"], "path": found["path"],
            "service": found["service"], "targets": found["targets"]}
    nested = found["path"].count("/") > 1
    if found["entities"] and not found["devices"] and (
            not found["all"] or (not nested
                                 and step_edit.top_level_steps(cfg) > 1)):
        short = house.label(found["entities"][0]) if not plural else ""
        return {"edit": {**base, "do": "drop", "drop": found["entities"]},
                "label": (f"Take out {short}" if short and len(short) <= 24
                          else "Fix the step"),
                "said": (f"Take {names} out of the step that would {doing}"
                         + ("; the rest of the automation runs as before."
                            if found["all"] else
                            "; the step still does the rest."))}
    return {"edit": {**base, "do": "disable"},
            "label": "Switch the step off",
            "said": (f"Switch off the step that would {doing}. It stays in "
                     "the automation, switched off, so you can still see "
                     "what it was for.")}


def _own_action_said(house: House, snap: dict, found: dict, who: str) -> str:
    """The action of the targets' own integration closest to the one the
    step sends, off the live action list, or plainly that it has none close
    (#1757): " To do it on <who>, call <action> instead (…)". "" when the
    action list or the targets' integration could not be read."""
    services = set(snap.get("services") or ())
    homes = sorted({str((house.registry.get(e) or {}).get("platform") or "")
                    for e in found.get("entities") or ()} - {""})
    if not services or not homes:
        return ""
    names = join_names([spell_integration(h) for h in homes])
    other = closest_action(found.get("service"), services, domains=homes)
    if other:
        return (f" To do it on {who}, call {other} instead: the {names} "
                "action closest to it.")
    return (f" {names} has no action close to {found.get('service')}, so "
            "there is none to send instead.")


def wrong_integration(snap: dict, now: float) -> list[dict]:
    """An automation that sends an integration's own action to something
    that integration does not control — a Z-Wave command to a lock that
    another integration provides. It can never work, and nothing says so
    until it runs: an automation for a rare moment may never have run.

    Read off the registries (`step_edit.wrong_integration`, the rule a
    drafted or accepted proposal is held to as well), for automations in
    `automations.yaml` (the ones brAIn can edit). One that already failed
    at that step is `auto.trace_error`'s row, which offers the same edit."""
    house = House(snap)
    maps = _registry_maps(house)
    if not maps["platform"]:
        return []
    out = []
    for item in _automations(house):
        if not item["id"] or not item["entity_id"]:
            continue
        found_all = step_edit.wrong_integration(item["config"], maps)
        if not found_all:
            continue
        if not house.should_report(item["entity_id"],
                                   "auto.wrong_integration"):
            continue
        key = f"automation.{item['id']}"
        runs = _traces_for(snap, key)
        last = runs[-1] if runs else {}
        said_item = {"kind": "Automation", "alias": item["alias"],
                     "key": key, "entity_id": item["entity_id"]}
        found = next((f for f in found_all
                      if not (last and _errored(last)
                              and last.get("last_step") == f["path"])), None)
        if found is None:
            continue
        hub = spell_integration(found["integration"])
        verb = ("are" if len(found["entities"]) + len(found["devices"]) > 1
                else "is")
        through = [f"{house.label(e)} is {_connected_through(house, e)}"
                   for e in found["entities"] if _connected_through(house, e)]
        change = _wrong_change(house, {**item, **said_item}, found)
        what = purpose(house, said_item)
        node = _walk_step(item["config"], found["path"])
        doing = _doing(house, node) or "do its job"
        who = join_names([house.label(e) for e in found["entities"]]
                         + [house.device_name(house.devices[d])
                            for d in found["devices"] if d in house.devices],
                         limit=3)
        out.append({
            "text": f"{_label('Automation', item)} sends a {hub} command "
                    "to something that is not a "
                    f"{hub} device",
            "headline": (f"{what[:1].upper() + what[1:]} sends a {hub} "
                         f"command to {who}"),
            "detail": (f"The step that would {doing} calls "
                       f"{found['service']}, a {hub} action, on {who}. "
                       + (join_names(through, limit=3) + ", not " + hub
                          + ". " if through else "")
                       + "Home Assistant refuses that step every time it "
                       "runs."),
            "shown_detail": (f"The step that would {doing} uses a {hub} "
                             "action, and "
                             + (f"{join_names(through, limit=3)}, not {hub}"
                                if through else f"{who} {verb} not on {hub}")
                             + ", so that step can never work."),
            "fix": change["said"] + _own_action_said(house, snap, found,
                                                     who),
            "fix_label": change["label"],
            "step_edit": change["edit"],
            "severity": "serious",
            "fixable": True,
            "entity_id": item["entity_id"],
            "evidence": evidence_for(found["entities"],
                                     f"not a {hub} device"),
            "touches": touches(house, said_item, node),
        })
    return out


# ---------------------------------------------------------------------------
# auto.flicker — a presence sensor flickering, and an automation answering
# every flicker (a light on and off with nobody there)
# ---------------------------------------------------------------------------

# The sensors whose flicker reads as somebody arriving or leaving.
FLICKER_CLASSES = frozenset({"motion", "occupancy", "presence"})
# A stay in the trigger's state shorter than this is a flicker.
FLICKER_S = 30
# Flickers in the logbook window before a card, and how many of them the
# automation answered: fewer is a sensor that blinked, not a light that
# keeps following it.
FLICKER_MIN = 5
FLICKER_ANSWERED_MIN = 3
# How soon after a flicker began the automation's move counts as its answer.
FLICKER_ANSWER_S = 15
# The wait is the longest flicker rounded up to this, plus one step.
FLICKER_STEP_S = 5


def _moves_by_entity(snap: dict) -> dict[str, list[dict]]:
    mined = snap.get("actions") or {}
    out: dict[str, list[dict]] = {}
    if not mined.get("available", True):
        return out
    for move in mined.get("actions") or ():
        if isinstance(move, dict) and move.get("entity_id") \
                and isinstance(move.get("ts"), (int, float)):
            out.setdefault(str(move["entity_id"]), []).append(move)
    for moves in out.values():
        moves.sort(key=lambda m: m["ts"])
    return out


def _short_stays(moves: list[dict], state: str) -> list[tuple[float, float]]:
    """(start, seconds) of every stay in ``state`` that ended, back in
    another state, within `FLICKER_S`."""
    out = []
    for here, after in zip(moves, moves[1:]):
        if str(here.get("state")) != state or str(after.get("state")) == state:
            continue
        held = after["ts"] - here["ts"]
        if 0 <= held < FLICKER_S:
            out.append((here["ts"], held))
    return out


def _was_on(moves: list[dict], at: float, now_state: str) -> bool | None:
    """Whether a binary sensor was on at ``at``, from its logbook moves; its
    present state when it did not move since; None when it cannot say."""
    before = [m for m in moves if m["ts"] <= at]
    if before:
        return str(before[-1].get("state")) == "on"
    if moves:
        return str(moves[0].get("state")) != "on"   # it moved TO its first
    return now_state == "on" if now_state in ("on", "off") else None


# A switch or sensor whose class makes it a safety or security thing: a
# wait on what drives it, or on what it triggers, is not offered.
_UNSAFE_CLASSES = frozenset({"siren", "valve", "lock", "safety", "smoke",
                             "gas", "carbon_monoxide", "moisture", "tamper",
                             "problem", "door", "garage_door", "gate",
                             "window", "opening", "garage", "vibration",
                             "heat", "cold"})
_SECURITY_DOMAINS = frozenset({"alarm_control_panel", "lock", "siren",
                               "valve"})


def _hold_allowed(house: House, config: dict, sensor: str) -> bool:
    """Whether `auto.flicker` may offer a wait: every step acts only on a
    light, fan, toggle helper or player (`step_edit.hold_safe`,
    which `_apply_hold` asks again), none of what it moves is a safety or
    security thing or protected, and the trigger sensor is not one either
    (its own class, or a device that is also an alarm panel, lock, siren
    or valve)."""
    if not step_edit.hold_safe(config):
        return False
    import automation_writer  # noqa: PLC0415 — the one protected list

    patterns = automation_writer.protected_patterns()
    key = "actions" if "actions" in config else "action"
    moved: list[str] = []
    for _path, step in step_edit._walk_steps(config.get(key), key):
        moved += _target_ids(step)[0]
    for eid in [*moved, sensor]:
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        reg = house.registry.get(eid) or {}
        klass = str(attrs.get("device_class") or reg.get("device_class")
                    or reg.get("original_device_class") or "")
        if klass in _UNSAFE_CLASSES or house._never_whole(eid, "") \
                or automation_writer.is_protected(eid, patterns):
            return False
        if any(domain_of(s) in _SECURITY_DOMAINS for s in house.siblings(eid)):
            return False
        # A light or fan that wraps a switch is judged as the switch: what
        # the switch drives (a siren's relay, a pump) is not readable.
        if str(reg.get("platform") or "") in step_edit.WRAPPER_PLATFORMS:
            return False
    return True


def _flicker_class(house: House, eid: str) -> str:
    attrs = (house.states.get(eid) or {}).get("attributes") or {}
    cls = str(attrs.get("device_class") or (house.registry.get(eid) or {})
              .get("original_device_class") or "")
    return cls if cls in FLICKER_CLASSES else ""


def flicker(snap: dict, now: float) -> list[dict]:
    """An automation answering a motion, occupancy or presence sensor that
    flickers — on and straight back off inside `FLICKER_S`, again and again
    — so the light it drives goes on and off with nobody there.

    Read off the logbook window the snapshot already mines (`actions`):
    how often the trigger flickered, how many of those the automation
    answered by moving something, and whether another sensor of the same
    kind in the same room saw anybody at those moments. The card's change
    is the one edit that stops it, as a typed edit (`step_edit` ``hold``):
    the trigger waits for the sensor to stay that way a little longer than
    the longest flicker. Only a state trigger on one such sensor with a
    `to:` and no wait of its own, in `automations.yaml`; nothing is filed
    when no wait under `step_edit.MAX_HOLD_S` would cover the flickers."""
    house = House(snap)
    moves = _moves_by_entity(snap)
    if not moves:
        return []
    out = []
    for item in _automations(house):
        if not item["id"] or not item["entity_id"]:
            continue
        cfg = item["config"]
        key = "triggers" if "triggers" in cfg else "trigger"
        answered_by_rule = [m for m in moves_all(moves)
                            if m.get("cause") == "automation"
                            and m.get("by") == item["entity_id"]]
        if not answered_by_rule:
            continue
        for i, trig in enumerate(_triggers(cfg)):
            row = _flicker_row(house, item, trig, f"{key}/{i}", moves,
                               answered_by_rule)
            if row:
                out.append(row)
                break
    return out


def moves_all(moves: dict[str, list[dict]]) -> list[dict]:
    return [m for rows in moves.values() for m in rows]


def _flicker_row(house: House, item: dict, trig: dict, path: str,
                 moves: dict, answers: list[dict]) -> dict | None:
    if _trigger_kind(trig) != "state" or "for" in trig or _disabled(trig):
        return None
    sensor = trig.get("entity_id")
    to = trig.get("to")
    if not isinstance(sensor, str) or not sensor.startswith("binary_sensor.") \
            or to not in ("on", "off") or not _flicker_class(house, sensor):
        return None
    if not _hold_allowed(house, item["config"], sensor):
        return None
    stays = _short_stays(moves.get(sensor) or [], to)
    if len(stays) < FLICKER_MIN:
        return None
    answered = [(start, held) for start, held in stays
                if any(start <= m["ts"] <= start + FLICKER_ANSWER_S
                       for m in answers)]
    if len(answered) < FLICKER_ANSWERED_MIN:
        return None
    longest = max(held for _, held in stays)
    seconds = (int(longest // FLICKER_STEP_S) + 1) * FLICKER_STEP_S
    seconds = max(seconds, 2 * FLICKER_STEP_S)
    if seconds > step_edit.MAX_HOLD_S:
        return None
    # And about the sensor: what the owner said of it (retired, broken)
    # reaches this check too (#1656, #1666).
    if not house.should_report(item["entity_id"], "auto.flicker") \
            or not house.should_report(sensor, "auto.flicker"):
        return None
    moved = list(dict.fromkeys(
        m["entity_id"] for m in answers
        if any(start <= m["ts"] <= start + FLICKER_ANSWER_S
               for start, _ in answered)))
    # Another sensor of the same kind in the same room: did it see anybody
    # while this one flickered?
    room = house.area_of(sensor)
    others = sorted(e for e in house.states
                    if e != sensor and e.startswith("binary_sensor.")
                    and _flicker_class(house, e) and room
                    and house.area_of(e) == room)
    quiet = 0
    if others:
        for start, held in answered:
            seen = [_was_on(moves.get(o) or [], start + held / 2,
                            str((house.states.get(o) or {}).get("state")))
                    for o in others]
            if all(s is False for s in seen):
                quiet += 1
    if others and quiet * 2 < len(answered):
        # The room's other sensor saw somebody at most of those moments:
        # the short stays may be real, and a wait would only make the
        # light late. Nothing is offered.
        return None
    name = house.label(sensor)
    lights = join_names([house.label(e) for e in moved], limit=3)
    said_item = {"kind": "Automation", "alias": item["alias"],
                 "key": f"automation.{item['id']}",
                 "entity_id": item["entity_id"]}
    state = "on" if to == "on" else "off"
    edit = {"id": item["id"], "path": path, "do": "hold", "entity": sensor,
            "to": to, "seconds": seconds}
    compare = (f" {join_names([house.label(o) for o in others], limit=2)}, "
               f"in the same room, saw nobody during {quiet} of them."
               if others else
               " No other sensor in that room to check it against.")
    return {
        "text": f"Automation '{item['alias']}' answers {name} flickering",
        "headline": f"{name} flickers, and {lights} follows it",
        "detail": (f"In the logbook window {name} went {state} and back "
                   f"within {FLICKER_S} seconds {len(stays)} times (the "
                   f"longest {round(longest)} seconds), and the automation "
                   f"moved {lights} after {len(answered)} of them."
                   + compare),
        "shown_detail": (f"{name} went {state} and straight back "
                         f"{len(stays)} times in the last day, never for "
                         f"more than {round(longest)} seconds, and "
                         f"{purpose(house, said_item)} moved {lights} "
                         f"after {len(answered)} of them." + compare),
        "fix": (f"Make it wait until {name} has been {state} for "
                f"{seconds} seconds before it acts. Every flicker was "
                "shorter than that, so it stops answering them; a longer "
                f"stay still works, {seconds} seconds later."),
        "fix_label": f"Wait {seconds} seconds",
        "step_edit": edit,
        "severity": "warning",
        "fixable": True,
        "entity_id": item["entity_id"],
        "evidence": (evidence_for([sensor], f"flickered {len(stays)} times")
                     + evidence_for(moved, "moved by the automation")),
        "touches": [sensor, *moved][:12],
    }


CHECKS = [
    {"id": "auto.flicker", "area": "automations",
     "title": "Automations answering a flickering sensor",
     "needs": ("states", "registry", "automations", "actions"),
     "run": flicker},
    {"id": "auto.wrong_integration", "area": "automations",
     "title": "Automations sending an integration's action to another's device",
     "needs": ("registry", "automations"), "run": wrong_integration},
    {"id": "auto.dead_ref", "area": "automations", "title": "Automations naming missing entities",
     "needs": ("states", "registry", "automations"), "run": dead_ref},
    {"id": "auto.trigger_unavailable", "area": "automations",
     "title": "Automations whose trigger is not reporting",
     "needs": ("states", "registry", "automations"), "run": trigger_unavailable},
    {"id": "auto.dead_target", "area": "automations",
     "title": "Automations targeting missing devices, areas, floors or labels",
     "needs": ("registry", "automations"), "run": dead_target},
    {"id": "auto.dead_service", "area": "automations", "title": "Automations calling missing services",
     "needs": ("services", "automations"), "run": dead_service},
    {"id": "auto.trace_error", "area": "automations", "title": "Automations whose last run failed",
     "needs": ("states", "traces"), "run": trace_error},
    {"id": "auto.condition_never_passes", "area": "automations",
     "title": "Automations whose condition never passes",
     "needs": ("states", "traces"), "run": condition_never_passes},
    {"id": "auto.already_running", "area": "automations",
     "title": "Automations ignoring triggers while still running",
     "needs": ("states", "traces"), "run": already_running},
    {"id": "auto.never_fired", "area": "automations", "title": "Automations that have never fired",
     "needs": ("states", "registry", "automations"), "run": never_fired},
    {"id": "auto.forgotten_off", "area": "automations", "title": "Automations left switched off",
     "needs": ("states", "registry", "automations"), "run": forgotten_off},
    {"id": "auto.duplicate", "area": "automations", "title": "Duplicate automations",
     "needs": ("registry", "automations"), "run": duplicate},
    {"id": "auto.blueprint_missing", "area": "automations", "title": "Automations on a missing blueprint",
     "needs": ("registry", "automations"), "run": blueprint_missing},
    {"id": "auto.conflict", "area": "automations",
     "title": "Automations undoing each other",
     # A Wrong is about the pair, so it is written under every rule the
     # row's evidence names, not only the one the row is filed under.
     "except_evidence": True,
     "needs": ("actions",), "run": conflicting},
    {"id": "auto.overridden", "area": "automations", "title": "Automations a person keeps undoing",
     "needs": ("actions",), "run": overridden},
    {"id": "auto.second_responder", "area": "automations",
     "title": "Something else answering as brAIn in Minecraft",
     "needs": ("automations",), "run": second_responder},
]

__all__ = ["CHECKS", "DAY"]
