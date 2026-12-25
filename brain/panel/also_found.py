"""Another device's own fault, found by a look that was sent for one thing.

An investigation answers about one thing, so a second fault it came across
was told in the first one's detail: it had no card and no step of its own,
it ended with the other's Done, and it was gone when the first claim was
turned away. The run names it here instead (`resident.CASE_SCHEMA`'s
`also`), typed: which device, what is wrong, the reading that shows it. A
device it only read in support of its claim is evidence and is not here,
and nothing reads a second fault out of a run's prose.

`sort_out` says which of them are reports; `areas.resident_cases` files
those at the ordinary door (`triage.gate`), where each waits for a look of
its own. **Whatever is not filed comes back with its reason**, for the
decision trail: a fault that was seen and not told about is written down.
"""
from __future__ import annotations

import re

from answers import FAULTS, clean_fault

# How many one investigation may bring. Each costs a place in a first look
# and perhaps an investigation of its own.
MOST = 2

SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "entity": {"type": "string"},
            "claim": {"type": "string"},
            "detail": {"type": "string"},
            "fault": {"type": "string", "enum": ["", *FAULTS]},
        },
        "required": ["entity", "claim", "detail"],
        "additionalProperties": False,
    },
}

# What an investigation is told of it, among its reply's fields.
FIELD = """\
- "also" — usually left out. When what you read shows ANOTHER device with a
  fault of its own, for a cause of its own, name it here and nowhere else:
  "entity" (the one you read it on), "claim" (one plain sentence on what is
  wrong with it), "detail" (the reading that shows it, and since when) and
  "fault". At most two, and no step: brAIn looks into each by itself. It
  counts whatever becomes of your claim, an empty one included. Several
  devices down for one cause are ONE claim, a device you read to support
  your claim is evidence for it, and never name one already in front of the
  homeowner."""

_ENTITY_RE = re.compile(r"[a-z_]+\.[a-z0-9_]+")


def named(replies) -> list[dict]:
    """The faults these replies named, one for each entity, the last reply
    first: a stronger run's words about a thing replace the first run's."""
    out: dict[str, dict] = {}
    for reply in reversed(list(replies)):
        rows = reply.get("also") if isinstance(reply, dict) else None
        for row in rows if isinstance(rows, list) else ():
            if not isinstance(row, dict):
                continue
            entity = str(row.get("entity") or "").strip().lower()
            claim, detail = (" ".join(str(row.get(k) or "").split())
                             for k in ("claim", "detail"))
            if entity or claim or detail:
                out.setdefault(entity or claim or detail, {
                    "entity_id": entity, "text": claim or detail,
                    "claim": claim or detail, "detail": detail,
                    "fault": clean_fault(row.get("fault"))})
    return list(out.values())


def sort_out(rows, *, own, read, names, settled, about
             ) -> tuple[list[dict], list[tuple[dict, str, str]]]:
    """``(to file, [(row, kind, why)])``: which of these faults are reports
    of their own, and why each other one is not, as a decision-trail kind
    and a sentence.

    ``own`` is every entity the claim they came with is about; ``read`` the
    entities the runs read, or None when that is not known, and then a
    thing Home Assistant has will do; ``names`` the registry (`_NAMES`);
    ``settled`` ``{entity: what the owner said}``; ``about`` answers for a
    row with the report brAIn already has of the same fault, or None.
    """
    def thing(eid: str) -> str:
        return str((names.get(eid) or {}).get("device") or eid)

    taken = {thing(e) for e in own if e}
    file, refused = [], []
    for row in rows:
        eid = row["entity_id"]
        kind, why = "held", ""
        if not _ENTITY_RE.fullmatch(eid) or not row["text"]:
            why = "The look did not say which device it is or what is wrong."
        elif eid in settled:
            kind, why = "exception", settled[eid]
        elif (eid not in read if read is not None
              else bool(names) and eid not in names):
            why = "The look named this device without having read it."
        elif thing(eid) in taken:
            why = "It is about the same device as the report it came with."
        elif (there := about(row)) is not None:
            kind = "dedupe"
            why = ("brAIn already has a report about it: “"
                   + str(there.get("claim") or there.get("text") or "") + "”.")
        elif len(file) >= MOST:
            why = f"brAIn takes at most {MOST} other problems from one look."
        if why:
            refused.append((row, kind, why))
            continue
        taken.add(thing(eid))
        file.append(row)
    return file, refused


__all__ = ["FIELD", "MOST", "SCHEMA", "named", "sort_out"]
