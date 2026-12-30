"""What still names an entity by its old id once the id is changed.

Home Assistant moves its own records of an entity to the new id and leaves
everything a person wrote alone. For most of that the cost is an automation
that stops. For a HomeKit Bridge it can be the reverse: its include and
exclude lists hold plain ids, so an entity the household kept away from Siri
by excluding it is excluded under a name nothing has any more, and the bridge
takes it in at its next reload. So a change of id carries the bridge's own
entries over with it, says which bridges those were, and says it first and
plainly where it could not.
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)

HOMEKIT = "homekit"
# `config_entries.SOURCE_IMPORT`: a bridge set up in configuration.yaml.
FROM_YAML = "import"
# A renamed entity leaves the state machine and comes back under its new id a
# moment later. A bridge that reloads in between starts without it.
BACK_WITHIN_S = 5.0
MORPH_PAGE = ("morph", "dashboard.yaml")


def _names(entity_id: str) -> re.Pattern:
    """The id as a word of its own: in a template, a list, `states.light.x`;
    never inside a longer id."""
    return re.compile(rf"(?<!\w){re.escape(entity_id)}(?!\w)")


def _places(node: Any, pattern: re.Pattern, path: str = "") -> Iterable[tuple[str, str]]:
    """(where, the text) for every string or key under ``node`` naming it."""
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}" if path else str(key)
            if isinstance(key, str) and pattern.search(key):
                yield here, key
            yield from _places(value, pattern, here)
    elif isinstance(node, (list, tuple)):
        for i, value in enumerate(node):
            yield from _places(value, pattern, f"{path}[{i}]")
    elif node is not None and not isinstance(node, (bool, int, float)):
        # A template is an object here, whose text is what somebody wrote.
        text = str(getattr(node, "template", node))
        if pattern.search(text):
            yield path, text


def in_templates(hass: HomeAssistant, entity_id: str,
                 referenced: Iterable[str]) -> dict[str, list[str]]:
    """Where automations and scripts name the id that Home Assistant's own
    list of what they use leaves out: inside a template or other text."""
    pattern, referenced, found = _names(entity_id), set(referenced), {}
    for domain in ("automation", "script"):
        for entity in getattr(hass.data.get(domain), "entities", None) or []:
            places = [where for where, text
                      in _places(getattr(entity, "raw_config", None), pattern)
                      if text.strip() != entity_id or entity.entity_id not in referenced]
            if places:
                found[entity.entity_id] = places
    return found


async def in_dashboards(hass: HomeAssistant, entity_id: str,
                        dashboards: Callable[[HomeAssistant], dict]) -> tuple[dict, list]:
    """{dashboard: [where]} for every card naming the id, and the dashboards
    that could not be read, which is not the same as not naming it."""
    pattern, found, unread = _names(entity_id), {}, []
    try:
        boards = dict(dashboards(hass))
    except Exception as exc:  # noqa: BLE001 — said in the answer
        _LOGGER.warning("Could not read the dashboards: %s", exc)
        boards, unread = {}, ["every dashboard"]
    for key, board in boards.items():
        name = key or "default"
        try:
            config = await board.async_load(False)
        except Exception as exc:  # noqa: BLE001 — one board, said in the answer
            # One nobody has edited is made up by Home Assistant each time.
            if type(exc).__name__ != "ConfigNotFound":
                unread.append(name)
            continue
        views = config.get("views") if isinstance(config, dict) else None
        places = []
        for where, _text in _places(config, pattern):
            at = re.match(r"views\[(\d+)\]\.?", where)
            view = views[int(at[1])] if at and isinstance(views, list) else None
            title = (view.get("title") or view.get("path")) if isinstance(view, dict) else None
            places.append(f"{title}: {where[at.end():]}" if title else where)
        if places:
            found[name] = places

    def morph() -> list[str] | None:
        try:
            with open(hass.config.path(*MORPH_PAGE), encoding="utf-8") as page:
                return [f"line {n}" for n, line in enumerate(page, 1) if pattern.search(line)]
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            return None

    lines = await hass.async_add_executor_job(morph)
    if lines is None:
        unread.append("Morph")
    elif lines:
        found["Morph"] = lines
    return found, unread


def _moved(node: Any, old: str, new: str) -> Any:
    """``node`` with the old id replaced wherever it stands alone: a list's
    entry, a per-entity setting's key, a linked sensor."""
    if isinstance(node, dict):
        return {(new if k == old else k): _moved(v, old, new) for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return list(dict.fromkeys(_moved(v, old, new) for v in node)) \
            if all(isinstance(v, str) for v in node) else [_moved(v, old, new) for v in node]
    return new if node == old else node


def _reaches(options: dict, entity_id: str, entry: Any) -> bool | None:
    """Whether the bridge's filter takes the entity in, as Core applies it: a
    hidden or settings entity only when it is named. None if it is unreadable."""
    try:
        from homeassistant.helpers.entityfilter import FILTER_SCHEMA  # noqa: PLC0415

        rule = FILTER_SCHEMA(dict(options.get("filter") or {}))
        if entry is not None and (entry.hidden_by or entry.entity_category):
            return bool(rule(entity_id) and rule.explicitly_included(entity_id))
        return bool(rule(entity_id))
    except Exception as exc:  # noqa: BLE001 — unknown is said as unknown
        _LOGGER.warning("Could not read a HomeKit Bridge's filter: %s", exc)
        return None


def homekit_plan(hass: HomeAssistant, old: str, new: str) -> list[dict]:
    """One row for every HomeKit Bridge the change of id touches: which list
    holds the old id, its options with the new one in its place, and whether
    the bridge reaches the entity before the change and after it."""
    reg_entry, plan = er.async_get(hass).async_get(old), []
    for entry in hass.config_entries.async_entries(HOMEKIT):
        options = dict(entry.options)
        if "filter" not in options and "filter" in entry.data:
            options["filter"] = entry.data["filter"]
        rule = options.get("filter") or {}
        lists = [side for side in ("exclude", "include")
                 if old in (rule.get(f"{side}_entities") or [])]
        # Nothing has the new id yet, so a list that names it is stale, and
        # an old include would win over the exclude being carried over.
        clean = {**options, "filter": {
            key: [v for v in value if v != new] if key.endswith("_entities") else value
            for key, value in rule.items()}} if lists else options
        moved = _moved(clean, old, new)
        before, after = _reaches(options, old, reg_entry), _reaches(moved, new, reg_entry)
        if lists or moved != options or before != after:
            plan.append({"entry": entry, "lists": lists, "options": moved,
                         "changes": moved != options, "before": before, "after": after,
                         "left": _reaches(options, new, reg_entry),
                         "yaml": entry.source == FROM_YAML})
    return plan


def _row(step: dict, new: str, *, done: bool | None) -> dict:
    """One bridge for the answer. ``done`` is None for a preview."""
    title, was = step["entry"].title or "HomeKit Bridge", step["before"]
    written = done is not False
    # A bridge set up in configuration.yaml takes the change like any other,
    # and is given its file's lists again when Home Assistant restarts.
    lasts = written and not (step["yaml"] and step["changes"])
    after = step["after"] if written else step["left"]
    row = {"bridge": title, "lists_holding_old_id": step["lists"]}
    if step["changes"]:
        row["would_carry_over" if done is None else "carried_over"] = \
            "until the next restart" if written and not lasts else written
    row.update(reachable_before=was, reachable_after=after)
    if written and not lasts:
        row["reachable_after_a_restart"] = step["left"]
    says = []
    if step["changes"] and not lasts:
        cost = ("HomeKit and Siri can reach an entity that was kept away from them"
                if was is False and step["left"] is not False
                else "HomeKit loses this entity" if was else "")
        if written:
            says.append(
                ("ONLY UNTIL THE NEXT RESTART: " if done is None else
                 "CARRIED OVER ONLY UNTIL THE NEXT RESTART: ")
                + f"{title} {'would list' if done is None else 'lists'} the new id now, "
                "and takes it up at its own next reload. It "
                "is set up in configuration.yaml, which still has the old id, which brAIn "
                "does not change, and which wins when Home Assistant restarts"
                + (f": from then on {cost}" if cost else "")
                + f". Put {new} there in place of the old id before restarting.")
        else:
            says.append(
                f"NOT CARRIED OVER: {title} still lists the old id. Put {new} on its list now, "
                + ("in configuration.yaml" if step["yaml"] else
                   "in Settings › Devices & services › HomeKit Bridge › Configure")
                + (f", or {cost}." if cost else "."))
    elif was is None or after is None:
        says.append(f"{title}'s filter could not be read, so whether it reaches the "
                    "entity is not known.")
    elif after and not was:
        says.append(f"{title} did not reach this entity and does under the new id, so "
                    "HomeKit and Siri can reach it from its next reload: its rules match "
                    "the new id differently. Exclude the new id there to keep it away.")
    elif was and not after:
        says.append(f"{title} reached this entity and does not under the new id, from "
                    "its next reload: its rules match the new id differently.")
    if says:
        row["warning"] = " ".join(says)
    return row


async def _carry(hass: HomeAssistant, step: dict) -> bool:
    if not step["changes"]:
        return True
    try:
        hass.config_entries.async_update_entry(step["entry"], options=step["options"])
    except Exception as exc:  # noqa: BLE001 — said in the answer, loudly
        _LOGGER.error("Could not carry an entity's new id over to the HomeKit Bridge %s: %s",
                      step["entry"].title, exc)
        return False
    return True


async def change(hass: HomeAssistant, old: str, new: str, *, dry_run: bool,
                 references: list[str], dashboards: Callable) -> dict:
    """Change the id, or preview it, and say everything that names the old one."""
    boards, unread = await in_dashboards(hass, old, dashboards)
    templates = in_templates(hass, old, references)
    plan = homekit_plan(hass, old, new)
    result: dict[str, Any] = {
        "dry_run": dry_run, "entity_id": old, "new_entity_id": new,
        "references_to_old_id": references,
        "templates_naming_old_id": templates,
        "dashboards_naming_old_id": boards,
    }
    if unread:
        result["dashboards_not_read"] = unread
    if references or templates or boards:
        result["note"] = (
            "These automations, scripts, scenes and dashboards name the old id and must "
            "be updated by hand. find_orphaned_references does not see ids inside "
            "templates or on dashboards.")
    if dry_run:
        rows = [_row(step, new, done=None) for step in plan]
    else:
        had_state = hass.states.get(old) is not None
        er.async_get(hass).async_update_entity(old, new_entity_id=new)
        done = {}
        # An excluded entity first, with nothing awaited since the change: a
        # bridge that reloads on its own meanwhile must find it excluded.
        for step in (s for s in plan if "exclude" in s["lists"]):
            done[id(step)] = await _carry(hass, step)
        rest = [s for s in plan if id(s) not in done]
        if had_state and any(s["changes"] for s in rest):
            for _ in range(int(BACK_WITHIN_S / 0.1)):
                if hass.states.get(new) is not None:
                    break
                await asyncio.sleep(0.1)
        for step in rest:
            done[id(step)] = await _carry(hass, step)
        rows = [_row(step, new, done=done[id(step)]) for step in plan]
    result["homekit_bridges"] = rows
    if said := [row["warning"] for row in rows if row.get("warning")]:
        # First in the answer: this is what may let somebody in.
        result = {"warning": " ".join(said), **result}
    return result
