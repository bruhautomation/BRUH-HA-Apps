"""Calculated (template) readings that are blank though what they read is not.

All that went at one moment are one card. Its text is its key, and is chosen
once: a card keeps the words it was filed in while any of its readings is still
blank, whoever leaves (`answer_ends.blank_cards` reads them back off the list,
To Do and the answers). An answer on the card covers the readings it named,
each for the stretch it was given in; one it did not name is a card of its own.
"""
from __future__ import annotations

from ._gone import at_least, goes_blank, lead, since
from ._util import House, entity_list, evidence_for, join_names, parse_ts

CHECK = "dev.unavailable"
# Went blank within this long of each other: together.
TOGETHER_S = 600


def rows(house: House, eids: list[str], sources: dict, now: float,
         alone) -> list[dict]:
    """The rows for ``eids``: ``alone(house, entity, step, now)`` writes the
    one for a reading by itself. None for one whose own week shows it going
    blank and coming back while what it reads is reporting."""
    cards = house.snap.get("blank_cards") or []
    used = {c["text"] for c in cards} | set(
        house.snap.get("blank_texts") or ())
    kept: dict[str, list[str]] = {}
    apart: list[str] = []
    fresh: list[tuple[float, str]] = []
    for eid in sorted(eids):
        if (sources.get(eid) and goes_blank(house, eid)
                and not house._never_covered(eid, CHECK)):  # noqa: SLF001
            house.gave_up(CHECK, [{"entity_id": eid}],
                          "it went blank and came back more than once in the "
                          "last week, and what it reads is reporting",
                          kind="explained")
            continue
        if not house.should_report(eid, CHECK):
            continue
        at = parse_ts(since(house, eid)) or 0.0
        card = next((c for c in cards if eid in c["items"] and (
            c["at"] is None or at <= c["at"] or at_least(house, eid))), None)
        if card is None:
            fresh.append((at, eid))
        elif card["group"]:
            kept.setdefault(card["text"], []).append(eid)
        else:
            apart.append(eid)
    # A card nobody has answered takes in what went with it.
    open_ = [(c["text"], [parse_ts(since(house, e)) or 0.0
                          for e in kept[c["text"]]])
             for c in cards if c["text"] in kept and not c["answered"]]
    groups: list[tuple[float, list[str]]] = []
    for at, eid in sorted(fresh):
        text = next((t for t, times in open_ if any(
            abs(at - other) <= TOGETHER_S for other in times)), "")
        if text:
            kept[text].append(eid)
        elif groups and at - groups[-1][0] <= TOGETHER_S:
            groups[-1][1].append(eid)
        else:
            groups.append((at, [eid]))
    for _at, group in groups:
        text = next((t for t in (
            _text(house, e) for e in sorted(group)) if t not in used), "")
        if len(group) == 1 or not text:
            apart += group
        else:
            used.add(text)
            kept[text] = group
    return ([alone(house, eid, _reads_said(house, [eid], sources), now)
             for eid in sorted(apart)]
            + [_row(house, text, sorted(group), sources, now)
               for text, group in sorted(kept.items())])


def _text(house: House, eid: str) -> str:
    import answer_ends  # noqa: PLC0415 — panel-local
    return house.name(eid) + answer_ends.BLANK_TAIL


def _row(house: House, text: str, group: list[str], sources: dict,
         now: float) -> dict:
    one = len(group) == 1
    first = min(group, key=lambda e: parse_ts(since(house, e)) or 0.0)
    said = lead(house, first, now)
    return {
        "text": text,
        "headline": (f"{house.label(group[0])} has no value" if one else
                     f"{len(group)} calculated readings went blank together"),
        "detail": f"{entity_list(house, group)}: no value "
                  f"{said[:1].lower() + said[1:]}.",
        "fix": _reads_said(house, group, sources),
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
        "items": group,
        "item_names": [house.label(e) for e in group],
        "evidence": evidence_for(group, "unavailable"),
    }


def _reads_said(house: House, eids: list[str], sources: dict) -> str:
    """The step for blank template sensors, saying what they read: only that
    can be why they are blank."""
    one = len(eids) == 1
    it, them = ("it", "it") if one else ("they", "them")
    reads = sorted(set().union(*(sources.get(e) or () for e in eids)),
                   key=house.label)
    where = ("open Settings > Devices & services > Helpers (or the YAML "
             f"{'it is' if one else 'they are'} written in) and check "
             f"{'its' if one else 'their'} template")
    if not reads or any(not sources.get(e) for e in eids):
        return (f"Home Assistant works {them} out from other readings: "
                f"{where}.")
    return (f"{it.capitalize()} {'is' if one else 'are'} worked out from "
            f"{join_names([house.label(r) for r in reads], 4)}, and "
            f"{'that is' if len(reads) == 1 else 'those are'} answering: "
            f"{where}.")


__all__ = ["TOGETHER_S", "rows"]
