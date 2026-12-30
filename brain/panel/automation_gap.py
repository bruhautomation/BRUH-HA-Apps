"""A report caused by how one of the house's automations is written.

An alert that waits for a door to open says nothing about a door already open.
The card then asked a person to work round it, by the automation's own times,
and the same gap came back the next time. The look names the automation here, typed, with the smallest change
that would cover it or why none is offered.

The step is then only what to do now, and the change is offered through the
one path every change takes: an `edit_file` action that needs consent, which
makes the card one brAIn can fix, planned and shown before anything is written.
Nothing runs from here.
"""
from __future__ import annotations

import re

import textclip

SCHEMA = {
    "type": "object",
    "properties": {
        "entity": {"type": "string"},
        "change": {"type": "string"},
        "why_not": {"type": "string"},
    },
    "required": ["entity"],
    "additionalProperties": False,
}

# What an investigation is told of it, among its reply's fields.
FIELD = """\
- "automation" — usually left out. When the cause is how one of the house's
  own automations is written (its trigger, a condition or a wait does not
  cover this case), its id in "entity" and in "change" the smallest change
  that would, one plain sentence ("Also send the alert when the door is
  already open at bedtime."); with none to offer, "why_not" says why in one.
  "fix" is then only what to do now ("Close the porch door."), never the
  automation's times or waits."""

MAX_SENTENCE = 220
_TIMED = re.compile(
    r"^(?P<do>[^,;]{6,}?)\s+(?:before|by|until|at|for)\s+(?:at\s+least\s+|"
    r"about\s+)?\d[\d:.]*\s*(?:[ap]\.?m\b\.?|(?:second|sec|minute|min|hour|hr)"
    r"s?\b|(?=[\s,.;]|$)).*$", re.I | re.S)
_OFTEN = re.compile(r"\b(?:an?|each|every|per)\s+(?:minute|hour|day|night|"
                    r"week|month|year)\b|\b(?:daily|weekly|monthly)\b", re.I)
_DENIES = re.compile(r"\b(?:not|never|don't|won't|wait|keep|leave|set)\b", re.I)


def _sentence(value) -> str:
    said = textclip.shorten(" ".join(str(value or "").split()), MAX_SENTENCE)
    return said if not said or said[-1] in ".!?" else said + "."


def do_now(step: str) -> str:
    """The step without the automation's own timing after it: "Turn the
    fan off by 9 PM, so the check sees it" is "Turn the fan off.". Only a plain
    act up to its first time or length is cut; a step that says not to do
    something, to wait, to keep, leave or set something, or how often to do it
    ("for 3 hours a day"), is kept whole."""
    said = " ".join(str(step or "").split())
    m = _TIMED.match(said)
    if not m or _DENIES.search(m["do"]) or _OFTEN.search(said) or re.search(r"[.!?]\s", m["do"]):
        return said
    return m["do"].rstrip() + "."


def settle(case: dict, names: dict, protected=None) -> dict:
    """The case with its automation's change as an offer, or the sentence why
    there is none. ``names`` is ``{entity_id: name}`` of the house's things:
    an automation it does not have is dropped, with nothing offered.
    ``protected(entity_id)`` says the household keeps it from being changed."""
    gap = case.pop("automation", None)
    if not isinstance(gap, dict):
        return case
    eid = str(gap.get("entity") or "").strip()
    if not eid.startswith("automation.") or eid not in names:
        return case
    name = " ".join(str(names[eid] or eid).split())
    out = {**case, "fix": do_now(case.get("fix")),
           "todo_text": do_now(case.get("todo_text"))}
    change, why = _sentence(gap.get("change")), _sentence(gap.get("why_not"))
    if protected is not None and protected(eid):
        change, why = "", "it is on your list of things brAIn may not change."
    if change:
        said = (f"brAIn can also change the “{name}” automation, and shows "
                f"you the change first: {change}")
        rest = [a for a in case.get("actions") or ()
                if a.get("shape") not in ("edit_file", "write_automation")]
        out["actions"] = [{"label": f"Change “{name}”", "shape": "edit_file",
                           "consent": True, "detail": f"{eid}: {change}"},
                          *rest]
        out["fixable"] = True
    else:
        said = (f"brAIn offers no change to the “{name}” automation: "
                + (why or "it could not work out one that is safe to suggest."))
    out["detail"] = " ".join(x for x in (
        str(case.get("detail") or "").strip(), said) if x)
    return out
