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

Three changes, and nothing else:

* ``remove`` — take the step out;
* ``drop`` — take the named entities out of the step's targets (the step
  goes if none are left);
* ``carry_on`` — mark the step ``continue_on_error: true`` so the steps
  after it still run.

Pure over a config dict; the caller reads the file.
"""
from __future__ import annotations

import copy
import re

DOS = ("remove", "drop", "carry_on")
_CONFIG_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_PATH_RE = re.compile(r"^[a-z_]+(?:/[a-z_0-9]+)*$")
_ENTITY_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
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
    out = {"id": entry_id, "path": path, "do": do}
    if do == "drop":
        drop = [str(e) for e in value.get("drop") or []
                if isinstance(e, str) and _ENTITY_RE.match(e)][:MAX_DROP]
        if not drop:
            return {}
        out["drop"] = drop
    return out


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


def apply(config: dict, edit: dict) -> dict | None:
    """``config`` with the edit made, or None when the step is not where
    the edit says (the automation changed since), or the result would be
    an automation with no action left."""
    edit = clean(edit)
    if not edit or not isinstance(config, dict):
        return None
    new = copy.deepcopy(config)
    parent, i = _parent(new, edit["path"])
    if parent is None or not isinstance(parent[i], dict):
        return None
    step = parent[i]
    service = str(step.get("action") or step.get("service") or "")
    if edit["do"] == "carry_on":
        if step.get("continue_on_error") is True:
            return None
        step["continue_on_error"] = True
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


def plan(edit: dict, config: dict, said: str) -> dict | None:
    """The plan a press on the card's button stores: one `edit_automation`
    op with the new config, the household's sentence as its one step.
    None when the edit no longer applies (then a model plans as before)."""
    edit = clean(edit)
    new = apply(config, edit)
    if new is None:
        return None
    return {
        "can_fix": True, "needs_you": False,
        "steps": [said],
        "summary": said,
        "risk": ("The automation stops doing that step; everything else in "
                 "it runs as before. Undo puts the old version back."
                 if edit["do"] != "carry_on" else
                 "A failure at that step is no longer reported as the "
                 "automation failing. Undo puts the old version back."),
        "ops": [{"op": "edit_automation", "id": edit["id"],
                 "new_config": new}],
    }
