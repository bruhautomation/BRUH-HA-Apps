"""The step a routine is missing, from what somebody does right after it.

`routines.follow_ons` says the sentence: on four of the five mornings the
morning routine ran since a lamp was set up, somebody turned the lamp on
by hand within a few minutes of it. This is the change that answers it:
the routine as it is, with one step added at the end that does what the
person kept doing, offered as a proposal with the numbers on the card.

It is the second producer whose config is an **edit** rather than an
addition, and it uses the same door the first one (`conditions.py`) built:
`edits` names the entry's id, and the accept path splices the person's own
automation back with one thing different (`automation_writer.apply_edit`).
Nothing here writes and nothing here enables anything: a proposal is a
card a person answers, and "Let brAIn act without asking" reaches nothing
unattended (docs/notes/actions-safety.md), so this is never applied on its
own.

**Four refusals.** An automation with no `id` (nothing stable to address,
Home Assistant's own editor cannot change it either); one that already
names the entity anywhere — a step, a condition, a trigger — because a
routine that mentions the lamp and still leaves it off is a decision, not
an omission; a protected target, asked at the producer as well as at the
writer; and an automation this file does not hold (a YAML package, a
blueprint), which is said rather than guessed at.
"""
from __future__ import annotations

import datetime as dt

import automation_writer
import conditions
import routines
from checks._util import House

SOURCE = "fold_in"

_VERB = {"on": "turning {name} on", "off": "turning {name} off",
         "open": "opening {name}", "closed": "closing {name}",
         "playing": "playing {name}", "paused": "pausing {name}"}


def step_for(entity_id: str, state: str, config: dict) -> dict | None:
    """The one step to add, in the spelling the automation already uses.

    Home Assistant reads `action:` and the older `service:` alike; an entry
    whose steps say `service:` gets one more that says `service:`, because
    rewriting somebody's file into the other spelling is this deciding how
    their file is written.
    """
    service = routines.service_for(entity_id, state)
    if not service:
        return None
    steps = _steps(config)
    key = "service" if any(isinstance(s, dict) and "service" in s
                           and "action" not in s for s in steps) else "action"
    return {key: service, "target": {"entity_id": entity_id}}


def _steps_key(config: dict) -> str:
    if "actions" in config:
        return "actions"
    if "action" in config:
        return "action"
    return ("action" if "trigger" in config and "triggers" not in config
            else "actions")


def _steps(config: dict) -> list:
    raw = config.get(_steps_key(config))
    if isinstance(raw, dict):
        return [raw]
    return list(raw) if isinstance(raw, list) else []


def with_step(config: dict, step: dict) -> dict:
    """The automation as it is, plus one step at the end. Nothing else moves."""
    out = dict(config)
    out[_steps_key(config)] = _steps(config) + [step]
    return out


def title_for(follow: dict, alias: str) -> str:
    verb = _VERB.get(follow.get("state") or "", "setting {name}")
    return f"Add {verb.format(name=follow.get('name') or 'it')} to {alias}"


_DID = {"on": "turned {name} on", "off": "turned {name} off",
        "open": "opened {name}", "closed": "closed {name}",
        "playing": "played {name}", "paused": "paused {name}"}


def _day(iso: str) -> str:
    try:
        d = dt.date.fromisoformat(str(iso))
    except ValueError:
        return ""
    return f"{d.strftime('%b')} {d.day}"


def why_for(follow: dict, alias: str) -> str:
    """The numbers, as numbers: how many days, out of how many, how soon."""
    did = _DID.get(follow.get("state") or "", "set {name}")
    lag = int(follow.get("lag_min") or 0)
    soon = ("within a minute of it" if lag < 1
            else f"about {lag} minute{'' if lag == 1 else 's'} after it")
    days, ran = int(follow.get("days") or 0), int(follow.get("ran_days") or 0)
    since = _day(follow.get("first") or "")
    return (f"On {days} of the {ran} days {alias} ran"
            f"{f' since {since}' if since else ''}, somebody "
            f"{did.format(name=follow.get('name') or 'it')} by hand {soon}. "
            f"{alias} does not do it; this adds it as the last step and "
            "changes nothing else.")


def build(snap: dict, found: list[dict] | None = None, tz=None,
          now: float | None = None,
          patterns: list[str] | None = None) -> list[dict]:
    """Every step this house's follow-ons can prove a routine is missing.

    `found` is `routines.follow_ons`'s answer; `None` mines the ledger.
    Each answer is a proposal object for `proposals.add`, carrying `edits`
    as `conditions.build`'s do, or `refused` with the sentence.
    """
    house = House(snap)
    if house.snap.get("automations") is None:
        return []                    # automations.yaml could not be read
    patterns = list(patterns or [])
    if found is None:
        found = routines.follow_ons(None, tz, now, None, patterns)
    index = conditions.index_automations(house)

    out: list[dict] = []
    for follow in found or []:
        entry = index.get(str(follow.get("automation") or ""))
        if not entry:
            continue                 # not in automations.yaml
        alias = entry["alias"]
        entity_id = str(follow.get("entity_id") or "")
        obj = {
            "kind": "automation",
            "source": SOURCE,
            "title": title_for(follow, alias),
            "why": why_for(follow, alias),
            "automation": {"entity_id": follow["automation"], "alias": alias,
                           "id": entry["id"]},
        }
        step = step_for(entity_id, str(follow.get("state") or ""),
                        entry["config"])
        if entity_id in house.entity_refs(entry["config"]):
            continue                 # it already names it: a decision
        if not step:
            continue
        if not entry["id"]:
            obj["refused"] = ("this automation has no `id` in "
                              "automations.yaml, so there is nothing stable "
                              "to address it by — Home Assistant's own editor "
                              "cannot change it either")
            out.append(obj)
            continue
        config = with_step(entry["config"], step)
        refusal = automation_writer._protected_refusal(config, patterns)
        if refusal:
            obj["refused"] = refusal
            out.append(obj)
            continue
        obj["config"] = config
        obj["edits"] = entry["id"]
        obj["base_hash"] = automation_writer.config_hash(entry["config"])
        out.append(obj)
    return out


__all__ = ["SOURCE", "build", "step_for", "title_for", "why_for",
           "with_step"]
